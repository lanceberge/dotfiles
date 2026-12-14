## Rules

- Avoid advice wherever possible in favor of hooks/custom modes or commands
- Do not guess at the purpose/format of any functions or variables. Read docs and evaluate elisp to validate assumptions
- Do not guess at solutions. If the best solution you have involves a substantial amount of custom lisp, read the web to find something cleaner before proceeding
- consult-jj should provide sensible defaults for all options, but should enable the user to configure those through customizable variables/keymaps/hooks
- Document all added customization options briefly in docs/customizations.org

## Look up documentation using `emacsclient`

```sh
# Function documentation
emacsclient -e '(substring-no-properties (documentation (symbol-function (quote example-symbol))))'

# Function source code
emacsclient -e '(+agent-lisp-function-source "example-symbol")'

# Variable value
emacsclient -e '(symbol-value (quote example-variable))'

# Variable documentation
emacsclient -e '(substring-no-properties (documentation-property (quote example-variable) (quote variable-documentation)))'

# View matching functions and variables
emacsclient -e '(+agent-lisp-apropos "pattern")'
```

## Style

Put core functions e.g. commands above helper functions that they call, never below
