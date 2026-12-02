package bridge

import (
	"bytes"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestResolveCredential(t *testing.T) {
	for _, tc := range []struct {
		name, raw, token string
		calls            int
	}{
		{"local", `{"token":"local"}`, "local", 0},
		{"bitwarden", `{"bws_secret_id":"fixture-id"}`, "remote", 1},
		{"no fallback", `{"token":"local","bws_secret_id":"fixture-id"}`, "", 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			calls := 0
			cfg, err := resolveConfig([]byte(tc.raw), func(id string) (string, error) {
				if id != "fixture-id" {
					t.Fatalf("unexpected secret reference: %s", id)
				}
				calls++
				return "remote", nil
			})
			if (err != nil) != (tc.token == "") || cfg.Token != tc.token || calls != tc.calls {
				t.Fatal("incorrect credential source or unexpected fallback")
			}
		})
	}
}

func TestMCPRelay(t *testing.T) {
	requests := []string{
		`{"jsonrpc":"2.0","method":"notifications/initialized"}`,
		`{"jsonrpc":"2.0","id":1,"method":"tools/list"}`,
		`{"jsonrpc":"2.0","id":"write","method":"tools/call","params":{"name":"vault_write","arguments":{"filename":"fixture.md"}}}`,
	}
	catalog := `{"jsonrpc":"2.0","id":1,"result":{"tools":[{"name":"vault_read"},{"name":"vault_write"},{"name":"vault_archive"}]}}`
	callReply := `{"jsonrpc":"2.0","id":"write","result":{"isError":true,"content":[]}}`
	seen := make(chan string, len(requests))
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.URL.Path != "/mcp" || r.Header.Get("Authorization") != "Bearer fixture" {
			t.Error("bridge sent invalid HTTP request")
		}
		body, err := io.ReadAll(r.Body)
		if err != nil {
			t.Error(err)
		}
		seen <- string(body)
		w.Header().Set("Content-Type", "application/json")
		switch string(body) {
		case requests[0]:
			w.WriteHeader(http.StatusAccepted)
		case requests[1]:
			fmt.Fprintln(w, catalog)
		case requests[2]:
			fmt.Fprintln(w, callReply)
		default:
			t.Error("unexpected request body")
			w.WriteHeader(http.StatusBadRequest)
		}
	}))
	defer server.Close()
	b := bridge{URL: server.URL + "/mcp", Token: "fixture", client: server.Client()}
	var out, diagnostics bytes.Buffer
	if err := b.serve(strings.NewReader(strings.Join(requests, "\n")), &out, &diagnostics); err != nil {
		t.Fatal(err)
	}
	if got := out.String(); got != catalog+"\n"+callReply+"\n" {
		t.Errorf("unexpected stdio replies: %s", got)
	}
	if diagnostics.Len() != 0 {
		t.Errorf("unexpected diagnostics: %s", &diagnostics)
	}
	close(seen)
	for _, want := range requests {
		if got := <-seen; got != want {
			t.Errorf("upstream got %q; want %q", got, want)
		}
	}
}
