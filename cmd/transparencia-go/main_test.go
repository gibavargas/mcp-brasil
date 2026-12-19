package main_test

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

var binPath string

func TestMain(m *testing.M) {
	tmpDir, err := os.MkdirTemp("", "transparencia-go-test-*")
	if err != nil {
		fmt.Fprintf(os.Stderr, "falha ao criar diretório temporário de teste: %v\n", err)
		os.Exit(1)
	}
	binName := "transparencia-go"
	if runtime.GOOS == "windows" {
		binName += ".exe"
	}
	binPath = filepath.Join(tmpDir, binName)

	buildCmd := exec.Command("go", "build", "-o", binPath, ".")
	if out, err := buildCmd.CombinedOutput(); err != nil {
		_ = os.RemoveAll(tmpDir)
		fmt.Fprintf(os.Stderr, "falha ao compilar transparencia-go para testes: %v\n%s\n", err, string(out))
		os.Exit(1)
	}

	code := m.Run()
	_ = os.RemoveAll(tmpDir)
	os.Exit(code)
}

func runCLI(t *testing.T, args ...string) []byte {
	t.Helper()
	cmd := exec.Command(binPath, args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		t.Fatalf("Comando falhou: %v\nStderr: %s", err, stderr.String())
	}
	return stdout.Bytes()
}

// runCLIRecusada executa a CLI esperando recusa da guarda anti-SSRF
// (exit != 0 e "recusada" no stderr), sem nenhuma requisição ao destino.
func runCLIRecusada(t *testing.T, args ...string) {
	t.Helper()
	cmd := exec.Command(binPath, args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err == nil {
		t.Fatalf("Comando deveria ser recusado, mas passou: %v\nStdout: %s", args, stdout.String())
	}
	if !strings.Contains(stderr.String(), "recusada") {
		t.Fatalf("Stderr deveria explicar a recusa SSRF: %q", stderr.String())
	}
}

func TestCLIListUFs(t *testing.T) {
	out := runCLI(t, "list-ufs", "--json")
	var ufs []map[string]any
	if err := json.Unmarshal(out, &ufs); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	if len(ufs) != 27 {
		t.Errorf("Esperava 27 UFs, obteve %d", len(ufs))
	}
}

func TestCLISearch(t *testing.T) {
	out := runCLI(t, "search", "Salvador", "--json")
	var res map[string]any
	if err := json.Unmarshal(out, &res); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	munis, ok := res["municipios"].([]any)
	if !ok || len(munis) == 0 {
		t.Fatalf("Esperava encontrar Salvador")
	}
	first := munis[0].(map[string]any)
	if first["nome"] != "Salvador" || first["uf"] != "BA" {
		t.Errorf("Primeiro resultado inesperado: %v", first)
	}
}

func TestCLIConnectMunicipio(t *testing.T) {
	out := runCLI(t, "connect-municipio", "3550308", "--json")
	var dossier map[string]any
	if err := json.Unmarshal(out, &dossier); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	if dossier["portal_transparencia_prefeitura"] == nil {
		t.Errorf("Campo portal_transparencia_prefeitura ausente")
	}
	if dossier["tribunal_contas_competente"] == nil {
		t.Errorf("Campo tribunal_contas_competente ausente")
	}
}

func TestCLIConnectEstado(t *testing.T) {
	out := runCLI(t, "connect-estado", "MG", "--json")
	var dossier map[string]any
	if err := json.Unmarshal(out, &dossier); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	est := dossier["estado"].(map[string]any)
	if est["uf"] != "MG" || est["nome"] != "Minas Gerais" {
		t.Errorf("Dossiê de estado inesperado: %v", est)
	}
}

func TestCLIStats(t *testing.T) {
	out := runCLI(t, "stats", "--json")
	var stats map[string]any
	if err := json.Unmarshal(out, &stats); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	if int(stats["total_municipios"].(float64)) != 5571 {
		t.Errorf("Total de municípios incorreto: %v", stats["total_municipios"])
	}
	if int(stats["total_ufs"].(float64)) != 27 {
		t.Errorf("Total de UFs incorreto: %v", stats["total_ufs"])
	}
}

func TestCLICompare(t *testing.T) {
	out := runCLI(t, "compare", "SP", "RJ", "3550308", "--json")
	var rel map[string]any
	if err := json.Unmarshal(out, &rel); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	itens := rel["itens"].([]any)
	if len(itens) != 3 {
		t.Errorf("Esperava 3 itens no comparativo, obteve %d", len(itens))
	}
}

func TestCLICNPJ(t *testing.T) {
	out := runCLI(t, "cnpj", "01613940000119", "--json")
	var dos map[string]any
	if err := json.Unmarshal(out, &dos); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	m, ok := dos["municipio"].(map[string]any)
	if !ok || m["nome"] != "Abadia de Goiás" {
		t.Fatalf("Esperava município Abadia de Goiás, obteve %v", m)
	}
}

func TestCLIUrlLocalRecusadaSSRF(t *testing.T) {
	// Antes este teste era e2e (discover+servidores) contra um mock via
	// --url http://127.0.0.1. A guarda anti-SSRF recusa --url local ou
	// http antes de qualquer requisição (ver pkg/transparencia/ssrf.go),
	// então o mock não é mais alcançável pela CLI; a lógica de
	// descoberta/consulta segue coberta em pkg/transparencia com client
	// injetado. Aqui fica a regressão da recusa.
	var hits atomic.Int64
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		hits.Add(1)
		_, _ = w.Write([]byte(`{}`))
	}))
	defer srv.Close()

	runCLIRecusada(t, "discover", "Serra da Saudade", "--uf", "MG", "--url", srv.URL, "--json")
	runCLIRecusada(t, "servidores", "Serra da Saudade", "--uf", "MG", "--url", srv.URL, "--limit", "5", "--json")
	runCLIRecusada(t, "discover", "Serra da Saudade", "--uf", "MG", "--url", "https://127.0.0.1/", "--json")
	runCLIRecusada(t, "discover", "Serra da Saudade", "--uf", "MG", "--url", "http://transparencia.exemplo.gov.br/", "--json")
	runCLIRecusada(t, "discover", "Serra da Saudade", "--uf", "MG", "--url", "https://169.254.169.254/latest/meta-data/", "--json")

	if hits.Load() != 0 {
		t.Errorf("mock local recebeu %d requisições; a recusa deveria ser antes de conectar", hits.Load())
	}
}

func TestCLIServeUrlLocalRecusadaSSRF(t *testing.T) {
	// Antes este teste exercitava o ranking (--ordem-salario-desc /
	// --ordem-valor-desc) contra um mock via --url http://127.0.0.1, que a
	// guarda anti-SSRF agora recusa; o ranking segue coberto em
	// pkg/transparencia (ranking_pagination_test.go). Aqui fica a recusa
	// do parâmetro ?url= no servidor HTTP embutido.
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	porta := ln.Addr().(*net.TCPAddr).Port
	_ = ln.Close()

	cmd := exec.Command(binPath, "serve", "--port", fmt.Sprint(porta))
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { _ = cmd.Process.Kill() }()

	base := fmt.Sprintf("http://127.0.0.1:%d", porta)
	deadline := time.Now().Add(10 * time.Second)
	for {
		resp, err := http.Get(base + "/health")
		if err == nil && resp.StatusCode == http.StatusOK {
			resp.Body.Close()
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("servidor não subiu")
		}
		time.Sleep(50 * time.Millisecond)
	}

	for _, alvo := range []string{
		"/api/discover?q=Serra+da+Saudade&uf=MG&url=http://127.0.0.1:8080/",
		"/api/servidores?q=Serra+da+Saudade&uf=MG&url=https://169.254.169.254/latest/meta-data/",
		"/api/despesas?q=Serra+da+Saudade&uf=MG&url=http://transparencia.exemplo.gov.br/",
	} {
		resp, err := http.Get(base + alvo)
		if err != nil {
			t.Fatalf("GET %s: %v", alvo, err)
		}
		resp.Body.Close()
		if resp.StatusCode != http.StatusBadRequest {
			t.Errorf("GET %s: status %d, esperava 400 (recusa SSRF)", alvo, resp.StatusCode)
		}
	}
}

func TestCLIMegasoftList(t *testing.T) {
	out := runCLI(t, "megasoft-list", "--uf", "MS", "--json")
	var munis []map[string]any
	if err := json.Unmarshal(out, &munis); err != nil {
		t.Fatalf("JSON inválido: %v", err)
	}
	if len(munis) != 2 {
		t.Errorf("Esperava 2 municípios de MS no Megasoft, obteve %d", len(munis))
	}
	foundTacuru := false
	for _, m := range munis {
		if m["nome"] == "Tacuru" && m["codigo_ibge"] == "5007950" {
			foundTacuru = true
		}
	}
	if !foundTacuru {
		t.Errorf("Tacuru não encontrado na listagem CLI Megasoft: %v", munis)
	}
}

func TestCLIModulosUrlLocalRecusadaSSRF(t *testing.T) {
	// Antes este teste exercitava os módulos Megasoft (diárias, obras,
	// convênios, legislação, concursos, servidor-detalhe) contra um mock
	// via --url http://127.0.0.1, que a guarda anti-SSRF agora recusa; os
	// módulos seguem cobertos em pkg/transparencia com client injetado.
	// Aqui fica a recusa nos comandos de módulo e na flag --url própria
	// do servidor-detalhe.
	var hits atomic.Int64
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		hits.Add(1)
		_, _ = w.Write([]byte(`{}`))
	}))
	defer srv.Close()

	for _, comando := range []string{"diarias", "obras", "convenios", "legislacao", "concursos"} {
		runCLIRecusada(t, comando, "Tacuru", "--uf", "MS", "--url", srv.URL, "--json")
	}
	runCLIRecusada(t, "servidor-detalhe", "Tacuru", "--matricula", "M100", "--uf", "MS", "--url", srv.URL, "--json")

	if hits.Load() != 0 {
		t.Errorf("mock local recebeu %d requisições; a recusa deveria ser antes de conectar", hits.Load())
	}
}
