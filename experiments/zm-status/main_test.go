package main

import (
	"strings"
	"testing"
)

func TestMemoryPercent(t *testing.T) {
	got := memoryPercent(strings.NewReader("MemTotal: 1000 kB\nMemAvailable: 250 kB\n"))
	if got != 75 {
		t.Fatalf("got %v, want 75", got)
	}
	if memoryPercent(strings.NewReader("")) != 0 {
		t.Fatal("empty input should give 0")
	}
}
