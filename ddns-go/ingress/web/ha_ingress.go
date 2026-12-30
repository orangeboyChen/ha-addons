package web

import (
	"net"
	"net/http"
	"os"
)

func isHomeAssistantIngress(r *http.Request) bool {
	if os.Getenv("DDNS_GO_HA_INGRESS") != "1" {
		return false
	}
	// Supervisor authenticates Ingress requests and connects from 172.30.32.2.
	// Use the TCP peer, since HTTP headers are controlled by the caller.
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	return err == nil && net.ParseIP(host).Equal(net.IPv4(172, 30, 32, 2))
}

func completeHomeAssistantCredentials(username, password string, hash func(string) (string, error)) (string, string, error) {
	if username == "" {
		username = "homeassistant"
	}
	if password != "" {
		return username, password, nil
	}
	password, err := hash(os.Getenv("DDNS_GO_HA_INGRESS_PASSWORD"))
	return username, password, err
}
