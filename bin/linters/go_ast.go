//go:build ignore

// Read Go source from JSON and return normalized function and comment measurements.
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"go/ast"
	"go/format"
	"go/parser"
	"go/scanner"
	"go/token"
	"os"
	"sort"
	"strings"
)

type input struct {
	Files map[string]string `json:"files"`
}

type function struct {
	Name       string `json:"name"`
	Line       int    `json:"line"`
	End        int    `json:"end"`
	Cyclomatic int    `json:"cyclomatic"`
	Cognitive  int    `json:"cognitive"`
}

type comment struct {
	Line   int    `json:"line"`
	Text   string `json:"text"`
	Exempt bool   `json:"exempt"`
}

type file struct {
	Path       string     `json:"path"`
	Difficulty float64    `json:"difficulty"`
	Functions  []function `json:"functions"`
	Comments   []comment  `json:"comments"`
}

func halsteadDifficulty(source string) float64 {
	files := token.NewFileSet()
	var lexer scanner.Scanner
	lexer.Init(files.AddFile("", files.Base(), len(source)), []byte(source), nil, scanner.ScanComments)
	operators, operands := map[string]bool{}, map[string]bool{}
	operandCount := 0
	for {
		_, kind, literal := lexer.Scan()
		if kind == token.EOF {
			break
		}
		if kind == token.COMMENT || kind == token.SEMICOLON || kind == token.PACKAGE || kind == token.IMPORT {
			continue
		}
		if kind == token.IDENT || kind.IsLiteral() {
			operands[literal] = true
			operandCount++
		} else {
			operators[kind.String()] = true
		}
	}
	if len(operands) == 0 {
		return 0
	}
	return float64(len(operators)) / 2 * float64(operandCount) / float64(len(operands))
}

type output struct {
	Files []file `json:"files"`
}

type cognitiveVisitor struct {
	score *int
	depth int
}

func (v cognitiveVisitor) Visit(node ast.Node) ast.Visitor {
	if node == nil {
		return nil
	}
	next := v
	switch n := node.(type) {
	case *ast.IfStmt, *ast.ForStmt, *ast.RangeStmt, *ast.SwitchStmt,
		*ast.TypeSwitchStmt, *ast.SelectStmt:
		*v.score += 1 + v.depth
		next.depth++
	case *ast.BinaryExpr:
		if n.Op == token.LAND || n.Op == token.LOR {
			*v.score++
		}
	case *ast.BranchStmt:
		if n.Label != nil {
			*v.score++
		}
	}
	return next
}

func complexity(body *ast.BlockStmt) (int, int) {
	cyclomatic, cognitive := 1, 0
	ast.Inspect(body, func(node ast.Node) bool {
		switch n := node.(type) {
		case *ast.IfStmt, *ast.ForStmt, *ast.RangeStmt:
			cyclomatic++
		case *ast.CaseClause:
			if len(n.List) > 0 {
				cyclomatic++
			}
		case *ast.CommClause:
			if n.Comm != nil {
				cyclomatic++
			}
		case *ast.BinaryExpr:
			if n.Op == token.LAND || n.Op == token.LOR {
				cyclomatic++
			}
		}
		return true
	})
	ast.Walk(cognitiveVisitor{score: &cognitive}, body)
	return cyclomatic, cognitive
}

func exportedDocs(tree *ast.File) map[token.Pos]bool {
	docs := make(map[token.Pos]bool)
	for _, decl := range tree.Decls {
		switch d := decl.(type) {
		case *ast.FuncDecl:
			if d.Name.IsExported() && d.Doc != nil {
				docs[d.Doc.Pos()] = true
			}
		case *ast.GenDecl:
			exported := false
			for _, spec := range d.Specs {
				switch s := spec.(type) {
				case *ast.TypeSpec:
					exported = s.Name.IsExported() || exported
					if s.Name.IsExported() && s.Doc != nil {
						docs[s.Doc.Pos()] = true
					}
				case *ast.ValueSpec:
					for _, name := range s.Names {
						if name.IsExported() {
							exported = true
							if s.Doc != nil {
								docs[s.Doc.Pos()] = true
							}
						}
					}
				}
			}
			if exported && d.Doc != nil {
				docs[d.Doc.Pos()] = true
			}
		}
	}
	return docs
}

func directive(text string) bool {
	text = strings.TrimSpace(text)
	return strings.HasPrefix(text, "//go:") ||
		strings.HasPrefix(text, "// +build ") ||
		strings.HasPrefix(text, "//line ") ||
		strings.HasPrefix(text, "//export ") ||
		strings.HasPrefix(text, "// #cgo ")
}

func measure(path, source string) (file, error) {
	fset := token.NewFileSet()
	tree, err := parser.ParseFile(fset, path, source, parser.ParseComments|parser.AllErrors)
	if err != nil {
		return file{}, err
	}
	result := file{Path: path, Difficulty: halsteadDifficulty(source), Functions: []function{}, Comments: []comment{}}
	for _, decl := range tree.Decls {
		fn, ok := decl.(*ast.FuncDecl)
		if !ok || fn.Body == nil {
			continue
		}
		name := fn.Name.Name
		if fn.Recv != nil && len(fn.Recv.List) > 0 {
			var receiver bytes.Buffer
			if err := format.Node(&receiver, fset, fn.Recv.List[0].Type); err != nil {
				return file{}, err
			}
			name = receiver.String() + "." + name
		}
		cyclomatic, cognitive := complexity(fn.Body)
		result.Functions = append(result.Functions, function{
			Name: name, Line: fset.Position(fn.Pos()).Line,
			End:        fset.Position(fn.End()).Line,
			Cyclomatic: cyclomatic, Cognitive: cognitive,
		})
	}
	docs := exportedDocs(tree)
	for _, group := range tree.Comments {
		for _, node := range group.List {
			start := fset.Position(node.Pos()).Line
			for offset, text := range strings.Split(node.Text, "\n") {
				result.Comments = append(result.Comments, comment{
					Line: start + offset, Text: text,
					Exempt: docs[group.Pos()] || directive(text),
				})
			}
		}
	}
	return result, nil
}

func main() {
	var request input
	if err := json.NewDecoder(os.Stdin).Decode(&request); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	paths := make([]string, 0, len(request.Files))
	for path := range request.Files {
		paths = append(paths, path)
	}
	sort.Strings(paths)
	result := output{Files: []file{}}
	for _, path := range paths {
		measured, err := measure(path, request.Files[path])
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
		result.Files = append(result.Files, measured)
	}
	if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
