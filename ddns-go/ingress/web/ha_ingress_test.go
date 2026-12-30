package web

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestHomeAssistantIngress(t *testing.T) {
	path := filepath.Join(t.TempDir(), "ddns-go.yaml")
	t.Setenv("DDNS_CONFIG_FILE_PATH", path)
	t.Setenv("DDNS_GO_HA_INGRESS", "1")
	if err := os.WriteFile(path, []byte("user:\n  username: test-user\n  password: fixture-password\nnotallowwanaccess: true\n"), 0o600); err != nil {
		t.Fatal(err)
	}

	originalCookie := cookieInSystem
	t.Cleanup(func() { cookieInSystem = originalCookie })
	cookieInSystem = &http.Cookie{Name: cookieName, Value: "test-session", Expires: time.Now().Add(time.Hour)}

	protected := Auth(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	})
	for _, test := range []struct {
		name, peer, cookie string
		disabled           bool
		want               int
	}{
		{"Supervisor without ddns-go login", "172.30.32.2:4000", "", false, http.StatusNoContent},
		{"IPv4-mapped Supervisor", "[::ffff:172.30.32.2]:4000", "", false, http.StatusNoContent},
		{"disabled Ingress", "172.30.32.2:4000", "", true, http.StatusTemporaryRedirect},
		{"other private peer", "172.30.32.20:4000", "", false, http.StatusTemporaryRedirect},
		{"unparseable peer", "172.30.32.2", "", false, http.StatusTemporaryRedirect},
		{"wrong cookie", "172.30.32.20:4000", "wrong-session", false, http.StatusTemporaryRedirect},
		{"native login", "172.30.32.20:4000", "test-session", false, http.StatusNoContent},
		{"WAN denied despite valid cookie", "198.51.100.1:4000", "test-session", false, http.StatusForbidden},
	} {
		t.Run(test.name, func(t *testing.T) {
			if test.disabled {
				t.Setenv("DDNS_GO_HA_INGRESS", "0")
			}
			request := httptest.NewRequest(http.MethodGet, "/", nil)
			request.RemoteAddr = test.peer
			// Forwarded headers do not authenticate a connection or change the WAN decision.
			request.Header.Set("X-Forwarded-For", "172.30.32.2")
			request.Header.Set("X-Real-IP", "172.30.32.2")
			request.Header.Set("X-Ingress-Path", "/test-ingress")
			if test.cookie != "" {
				request.AddCookie(&http.Cookie{Name: cookieName, Value: test.cookie})
			}
			response := httptest.NewRecorder()
			protected(response, request)
			if response.Code != test.want {
				t.Fatalf("status = %d, want %d", response.Code, test.want)
			}
		})
	}

	t.Run("expired native login", func(t *testing.T) {
		expiration := cookieInSystem.Expires
		t.Cleanup(func() { cookieInSystem.Expires = expiration })
		cookieInSystem.Expires = time.Now().Add(-time.Hour)
		request := httptest.NewRequest(http.MethodGet, "/", nil)
		request.RemoteAddr = "172.30.32.20:4000"
		request.AddCookie(&http.Cookie{Name: cookieName, Value: "test-session"})
		response := httptest.NewRecorder()
		protected(response, request)
		if response.Code != http.StatusTemporaryRedirect {
			t.Fatalf("expired session returned %d", response.Code)
		}
	})

	t.Run("save credentials stay protected", func(t *testing.T) {
		save := Auth(Save)
		for _, test := range []struct {
			name, peer string
			body       string
			withCookie bool
			wantStatus int
			wantSaved  bool
		}{
			{"unauthenticated", "172.30.32.20:4000", "{}", false, http.StatusTemporaryRedirect, false},
			{"regular login still requires credentials", "172.30.32.20:4000", "{}", true, http.StatusOK, false},
			{"Supervisor cannot save a weak password", "172.30.32.2:4000", `{"Password":"a"}`, false, http.StatusOK, false},
			{"Supervisor uses internal credentials", "172.30.32.2:4000", `{"NotAllowWanAccess":true}`, false, http.StatusOK, true},
		} {
			t.Run(test.name, func(t *testing.T) {
				request := httptest.NewRequest(http.MethodPost, "/save", strings.NewReader(test.body))
				request.RemoteAddr = test.peer
				request.Header.Set("X-Ingress-Path", "/test-ingress")
				if test.withCookie {
					request.AddCookie(&http.Cookie{Name: cookieName, Value: "test-session"})
				}
				response := httptest.NewRecorder()
				save(response, request)
				if response.Code != test.wantStatus {
					t.Fatalf("status = %d, want %d", response.Code, test.wantStatus)
				}
				if response.Code != http.StatusOK {
					return
				}
				var payload struct{ Result string }
				if err := json.Unmarshal(response.Body.Bytes(), &payload); err != nil {
					t.Fatal(err)
				}
				if (payload.Result == "ok") != test.wantSaved {
					t.Fatal("unexpected save result")
				}
			})
		}
	})
}
