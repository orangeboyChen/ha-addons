package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const authFixture = `package web
import "github.com/jeessy2/ddns-go/v99/config"

func unrelated() {}

func Auth(handler ViewFunc) ViewFunc {
	return func(writer http.ResponseWriter, incoming *http.Request) {
		cookieInWeb, err := incoming.Cookie(cookieName)
		if err != nil { return }

		conf, _ := config.GetConfigCached()
		if conf.NotAllowWanAccess { checkWAN() }
		checkAnotherPolicy() // Upstream edits between the guards are preserved.

		if cookieInSystem.Value != "" &&
			cookieInSystem.Value == cookieInWeb.Value &&
			cookieInSystem.Expires.After(time.Now()) {
			handler(writer, incoming)
		}
	}
}
`

const saveFixture = `package web

func helper() {}

func checkAndSave(incoming *http.Request) string {
	conf := someConfig()
	if conf.Username == "" || conf.Password == "" { return "missing" }
	return "ok"
}
`

func TestApplyIngress(t *testing.T) {
	for _, test := range []struct {
		name, auth, save, wantError string
	}{
		{"changed context", authFixture, saveFixture, ""},
		{"changed token", strings.Replace(authFixture, "Expires.After", "Expires.Before", 1), saveFixture, "valid-cookie"},
		{"different error source", strings.Replace(authFixture, "if err != nil", "err = otherCheck(); if err != nil", 1), saveFixture, "request cookie lookup"},
		{"missing WAN guard", strings.Replace(authFixture, "conf.NotAllowWanAccess", "false", 1), saveFixture, "WAN access"},
		{"ambiguous cookie guard", strings.Replace(authFixture, "if err != nil { return }", "if err != nil { return }; if err != nil { return }", 1), saveFixture, "ambiguous missing-cookie"},
		{"changed save", authFixture, strings.Replace(saveFixture, "conf.Password", "conf.Hash", 1), "required credentials"},
	} {
		t.Run(test.name, func(t *testing.T) {
			dir := t.TempDir()
			authPath, savePath := filepath.Join(dir, "auth.go"), filepath.Join(dir, "save.go")
			writeFixture(t, authPath, test.auth)
			writeFixture(t, savePath, test.save)
			err := applyIngress(dir)
			auth := readFixture(t, authPath)
			save := readFixture(t, savePath)
			if test.wantError != "" {
				if err == nil || !strings.Contains(err.Error(), test.wantError) {
					t.Fatalf("expected %q compatibility error, got %v", test.wantError, err)
				}
				if auth != test.auth || save != test.save {
					t.Fatal("an incompatible checkout was changed")
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			if !strings.Contains(auth, "if err != nil && !isHomeAssistantIngress(incoming)") ||
				!strings.Contains(auth, "if isHomeAssistantIngress(incoming) ||") ||
				!strings.Contains(auth, "checkAnotherPolicy()") ||
				!strings.Contains(auth, "/v99/config") ||
				!strings.Contains(save, "if isHomeAssistantIngress(incoming)") {
				t.Fatal("expected both edits with unrelated upstream code preserved")
			}
		})
	}
}

func writeFixture(t *testing.T, path, contents string) {
	t.Helper()
	if err := os.WriteFile(path, []byte(contents), 0o600); err != nil {
		t.Fatal(err)
	}
}

func readFixture(t *testing.T, path string) string {
	t.Helper()
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return string(data)
}
