//go:build ignore

// Measure the supplied Go files.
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
	"strings"
)

type function struct {
	Name       string `json:"symbol"`
	Line       int    `json:"line"`
	End        int    `json:"end_line"`
	Cyclomatic int    `json:"cyclomatic"`
	Cognitive  int    `json:"cognitive"`
}

type comment struct {
	Line   int `json:"line"`
	Column int `json:"column"`
	End    int `json:"end_line"`
}

type file struct {
	Error      string     `json:"error,omitempty"`
	Difficulty float64    `json:"difficulty"`
	Functions  []function `json:"functions"`
	Comments   []comment  `json:"comments"`
}

func halsteadDifficulty(source []byte) float64 {
	files := token.NewFileSet()
	var lexer scanner.Scanner
	lexer.Init(files.AddFile("", files.Base(), len(source)), source, nil, scanner.ScanComments)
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

func measure(path string) (file, error) {
	source, err := os.ReadFile(path)
	if err != nil {
		return file{}, err
	}
	fset := token.NewFileSet()
	tree, err := parser.ParseFile(fset, path, source, parser.ParseComments|parser.AllErrors|parser.SkipObjectResolution)
	if err != nil {
		return file{}, err
	}
	result := file{Functions: []function{}, Comments: []comment{}}
	docs := exportedDocs(tree)
	for _, group := range tree.Comments {
		if docs[group.Pos()] {
			continue
		}
		for _, node := range group.List {
			if directive(node.Text) {
				continue
			}
			start := fset.PositionFor(node.Pos(), false)
			result.Comments = append(result.Comments, comment{
				Line: start.Line, Column: start.Column, End: fset.PositionFor(node.End(), false).Line,
			})
		}
	}
	if strings.HasSuffix(path, "_test.go") {
		return result, nil
	}
	result.Difficulty = halsteadDifficulty(source)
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
			Name: name, Line: fset.PositionFor(fn.Pos(), false).Line,
			End:        fset.PositionFor(fn.End(), false).Line,
			Cyclomatic: cyclomatic, Cognitive: cognitive,
		})
	}
	return result, nil
}

func main() {
	var paths []string
	if err := json.NewDecoder(os.Stdin).Decode(&paths); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	result := make(map[string]file)
	for _, path := range paths {
		measured, err := measure(path)
		if err != nil {
			measured.Error = err.Error()
		}
		result[path] = measured
	}
	if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
