// Package bridge relays Nook stdio requests to stateless HTTPS MCP endpoints.
package bridge

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"mime"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"os/user"
	"regexp"
	"time"
)

type bridge struct {
	URL         string `json:"url"`
	Token       string `json:"token"`
	BWSSecretID string `json:"bws_secret_id"`
	client      *http.Client
}

func loadConfig(service string) (bridge, error) {
	var b bridge
	invalid := fmt.Errorf("missing or invalid Keychain item %s", service)
	account, err := user.Current()
	if err != nil {
		return b, invalid
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	raw, err := exec.CommandContext(ctx, "/usr/bin/security", "find-generic-password", "-s", service, "-a", account.Username, "-w").Output()
	if err != nil {
		return b, invalid
	}
	b, err = resolveConfig(raw, func(id string) (string, error) { return bitwardenToken(ctx, account.HomeDir, id) })
	if err != nil {
		return b, fmt.Errorf("%s: %w", service, err)
	}
	target, err := url.Parse(b.URL)
	if err != nil || target.Scheme != "https" || target.Hostname() == "" || target.EscapedPath() != "/mcp" ||
		target.User != nil || target.RawQuery != "" || target.ForceQuery || target.Fragment != "" ||
		!regexp.MustCompile(`^[A-Za-z0-9._~+/=-]+$`).MatchString(b.Token) {
		return b, invalid
	}
	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.Proxy = nil
	b.client = &http.Client{
		Transport:     transport,
		Timeout:       20 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	return b, nil
}

func resolveConfig(raw []byte, fetch func(string) (string, error)) (bridge, error) {
	var b bridge
	if json.Unmarshal(raw, &b) != nil || (b.Token == "") == (b.BWSSecretID == "") {
		return bridge{}, fmt.Errorf("configure exactly one bearer token source")
	}
	if b.BWSSecretID != "" {
		token, err := fetch(b.BWSSecretID)
		if err != nil || token == "" {
			return bridge{}, fmt.Errorf("Bitwarden secret unavailable")
		}
		b.Token = token
	}
	return b, nil
}

func bitwardenToken(ctx context.Context, home, id string) (string, error) {
	failed := fmt.Errorf("Bitwarden secret lookup failed")
	if !regexp.MustCompile(`^[0-9a-fA-F-]{36}$`).MatchString(id) {
		return "", failed
	}
	bootstrap, err := exec.CommandContext(ctx, "/usr/bin/security", "find-generic-password", "-s", "bitwarden-secrets-manager", "-w").Output()
	if err != nil || len(bytes.TrimSpace(bootstrap)) == 0 {
		return "", failed
	}
	cmd := exec.CommandContext(ctx, home+"/.nix-profile/bin/bws", "--server-url", "https://vault.bitwarden.eu", "secret", "get", id)
	cmd.Env = []string{"HOME=" + home, "PATH=/usr/bin:/bin", "BWS_ACCESS_TOKEN=" + string(bytes.TrimSpace(bootstrap))}
	raw, err := cmd.Output()
	var secret struct {
		ID    string `json:"id"`
		Value string `json:"value"`
	}
	if err != nil || json.Unmarshal(raw, &secret) != nil || secret.ID != id {
		return "", failed
	}
	return secret.Value, nil
}

type envelope struct {
	JSONRPC string          `json:"jsonrpc"`
	ID      json.RawMessage `json:"id"`
	Method  string          `json:"method"`
}

func (b bridge) post(line []byte, id json.RawMessage) (json.RawMessage, error) {
	failed := fmt.Errorf("upstream MCP connection or response failed")
	req, err := http.NewRequest(http.MethodPost, b.URL, bytes.NewReader(line))
	if err != nil {
		return nil, failed
	}
	req.Header.Set("Authorization", "Bearer "+b.Token)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json, text/event-stream")
	res, err := b.client.Do(req)
	if err != nil {
		return nil, failed
	}
	defer res.Body.Close()
	if res.StatusCode < 200 || res.StatusCode >= 300 {
		return nil, fmt.Errorf("upstream MCP HTTP %d", res.StatusCode)
	}
	if id == nil {
		_, err := io.Copy(io.Discard, res.Body)
		if err != nil {
			return nil, failed
		}
		return nil, nil
	}
	mediaType, _, _ := mime.ParseMediaType(res.Header.Get("Content-Type"))
	var reply json.RawMessage
	var header envelope
	if mediaType != "application/json" || json.NewDecoder(res.Body).Decode(&reply) != nil ||
		json.Unmarshal(reply, &header) != nil || header.JSONRPC != "2.0" || !bytes.Equal(header.ID, id) {
		return nil, failed
	}
	return reply, nil
}

func (b bridge) serve(in io.Reader, out, diagnostics io.Writer) error {
	scanner := bufio.NewScanner(in)
	scanner.Buffer(nil, 16<<20)
	writer := json.NewEncoder(out)
	writer.SetEscapeHTML(false)
	for scanner.Scan() {
		line := scanner.Bytes()
		if len(bytes.TrimSpace(line)) == 0 {
			continue
		}
		var request envelope
		var response json.RawMessage
		var detail string
		code := -32000
		if json.Unmarshal(line, &request) != nil || request.JSONRPC != "2.0" || request.Method == "" {
			request.ID = json.RawMessage("null")
			code, detail = -32600, "Invalid JSON-RPC request"
		} else {
			var err error
			response, err = b.post(line, request.ID)
			if err != nil {
				detail = err.Error()
			}
		}
		if detail != "" {
			if request.ID == nil {
				fmt.Fprintln(diagnostics, detail)
				continue
			}
			if err := writer.Encode(map[string]any{"jsonrpc": "2.0", "id": request.ID,
				"error": map[string]any{"code": code, "message": detail}}); err != nil {
				return err
			}
		} else if response != nil {
			if err := writer.Encode(response); err != nil {
				return err
			}
		}
	}
	return scanner.Err()
}

// Main runs a launcher bound to one Keychain service.
func Main(service string) {
	if len(os.Args) != 1 {
		fmt.Fprintln(os.Stderr, "this launcher takes no arguments")
		os.Exit(1)
	}
	b, err := loadConfig(service)
	if err == nil {
		err = b.serve(os.Stdin, os.Stdout, os.Stderr)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
