// apply.go adapts the upstream web handlers without depending on imports or line numbers.
package main

import (
	"bytes"
	"fmt"
	"go/ast"
	"go/format"
	"go/parser"
	"go/token"
	"log"
	"os"
	"path/filepath"
	"slices"
	"strings"
)

func main() {
	log.SetFlags(0)
	if err := applyIngress("web"); err != nil {
		log.Fatalf("Home Assistant Ingress compatibility: %v", err)
	}
}

func applyIngress(webDir string) error {
	files := []struct {
		name, function string
		transform      func([]byte, *token.FileSet, *ast.FuncDecl) ([]byte, error)
	}{
		{"auth.go", "Auth", adaptAuth},
		{"save.go", "checkAndSave", adaptSave},
	}
	outputs := make([][]byte, len(files))
	for i, file := range files {
		path := filepath.Join(webDir, file.name)
		source, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		fset := token.NewFileSet()
		tree, err := parser.ParseFile(fset, path, source, parser.SkipObjectResolution)
		if err != nil {
			return err
		}
		var fn *ast.FuncDecl
		for _, node := range tree.Decls {
			if decl, ok := node.(*ast.FuncDecl); ok && decl.Recv == nil && decl.Name.Name == file.function {
				fn = decl
				break
			}
		}
		if fn == nil || fn.Body == nil {
			return fmt.Errorf("%s: %s function body not found", path, file.function)
		}
		updated, err := file.transform(source, fset, fn)
		if err != nil {
			return fmt.Errorf("%s: %w", path, err)
		}
		outputs[i], err = format.Source(updated)
		if err != nil {
			return fmt.Errorf("%s: format generated source: %w", path, err)
		}
	}
	for i, file := range files {
		if err := os.WriteFile(filepath.Join(webDir, file.name), outputs[i], 0o644); err != nil {
			return err
		}
	}
	return nil
}

func adaptAuth(source []byte, fset *token.FileSet, fn *ast.FuncDecl) ([]byte, error) {
	if len(fn.Body.List) != 1 {
		return nil, fmt.Errorf("Auth must return a single handler")
	}
	ret, ok := fn.Body.List[0].(*ast.ReturnStmt)
	if !ok || len(ret.Results) != 1 {
		return nil, fmt.Errorf("Auth must return a single handler")
	}
	handler, ok := ret.Results[0].(*ast.FuncLit)
	if !ok {
		return nil, fmt.Errorf("Auth must return a handler literal")
	}
	request, err := requestParam(handler.Type)
	if err != nil {
		return nil, err
	}
	missing, err := guard(handler.Body, "missing-cookie", "err != nil")
	if err != nil {
		return nil, err
	}
	index := slices.Index(handler.Body.List, ast.Stmt(missing))
	if index < 1 || !cookieLookup(handler.Body.List[index-1], request) {
		return nil, fmt.Errorf("missing-cookie guard must immediately follow the request cookie lookup")
	}
	wan, err := guard(handler.Body, "WAN access", "conf.NotAllowWanAccess")
	if err != nil {
		return nil, err
	}
	valid, err := guard(handler.Body, "valid-cookie",
		`cookieInSystem.Value != "" && cookieInSystem.Value == cookieInWeb.Value && cookieInSystem.Expires.After(time.Now())`)
	if err != nil {
		return nil, err
	}
	if !(missing.Pos() < wan.Pos() && wan.Pos() < valid.Pos()) {
		return nil, fmt.Errorf("expected the WAN access guard between the cookie guards")
	}

	// Only the cookie requirement changes. The upstream WAN guard still runs.
	trusted := "isHomeAssistantIngress(" + request + ")"
	start, end := fset.Position(valid.Cond.Pos()).Offset, fset.Position(valid.Cond.End()).Offset
	source = []byte(string(source[:start]) + trusted + " || (" + string(source[start:end]) + ")" + string(source[end:]))
	end = fset.Position(missing.Cond.End()).Offset
	return []byte(string(source[:end]) + " && !" + trusted + string(source[end:])), nil
}

func adaptSave(source []byte, fset *token.FileSet, fn *ast.FuncDecl) ([]byte, error) {
	request, err := requestParam(fn.Type)
	if err != nil {
		return nil, err
	}
	required, err := guard(fn.Body, "required credentials", `conf.Username == "" || conf.Password == ""`)
	if err != nil {
		return nil, err
	}
	offset := fset.Position(required.Pos()).Offset
	return []byte(string(source[:offset]) + fmt.Sprintf(`if isHomeAssistantIngress(%s) {
		username, password, err := completeHomeAssistantCredentials(conf.Username, conf.Password, conf.CheckPassword)
		if err != nil {
			return err.Error()
		}
		conf.Username, conf.Password = username, password
	}
	`, request) + string(source[offset:])), nil
}

func cookieLookup(stmt ast.Stmt, request string) bool {
	assign, ok := stmt.(*ast.AssignStmt)
	return ok && assign.Tok == token.DEFINE && len(assign.Lhs) == 2 && len(assign.Rhs) == 1 &&
		expression(assign.Lhs[0]) == "cookieInWeb" && expression(assign.Lhs[1]) == "err" &&
		expression(assign.Rhs[0]) == request+".Cookie(cookieName)"
}

func requestParam(fn *ast.FuncType) (string, error) {
	for _, param := range fn.Params.List {
		if len(param.Names) == 1 && expression(param.Type) == "*http.Request" {
			return param.Names[0].Name, nil
		}
	}
	return "", fmt.Errorf("expected an http.Request parameter")
}

// Match direct guards by syntax. Accept reformatting and surrounding edits,
// but require a single match so a changed authorization flow fails the build.
func guard(body *ast.BlockStmt, name, condition string) (*ast.IfStmt, error) {
	var match *ast.IfStmt
	for _, stmt := range body.List {
		if branch, ok := stmt.(*ast.IfStmt); ok && branch.Init == nil && branch.Else == nil &&
			expression(branch.Cond) == condition {
			if match != nil {
				return nil, fmt.Errorf("ambiguous %s guard", name)
			}
			match = branch
		}
	}
	if match == nil {
		return nil, fmt.Errorf("expected %s guard", name)
	}
	return match, nil
}

func expression(expr ast.Expr) string {
	var rendered bytes.Buffer
	_ = format.Node(&rendered, token.NewFileSet(), expr)
	return strings.Join(strings.Fields(rendered.String()), " ")
}
