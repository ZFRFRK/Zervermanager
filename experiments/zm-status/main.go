// Command zm-status prints this Linux server's load, memory and disk use as JSON.
// Experimental: Zervermanager does not depend on it.
package main

import (
	"bufio"
	"encoding/json"
	"io"
	"os"
	"strconv"
	"strings"
	"syscall"
)

type status struct {
	Load1         float64 `json:"load_1m"`
	MemoryPercent float64 `json:"memory_percent"`
	DiskPercent   float64 `json:"disk_percent"`
}

// memoryPercent reads the /proc/meminfo format and returns the share in use.
func memoryPercent(r io.Reader) float64 {
	values := map[string]float64{}
	for s := bufio.NewScanner(r); s.Scan(); {
		if f := strings.Fields(s.Text()); len(f) >= 2 {
			values[f[0]], _ = strconv.ParseFloat(f[1], 64)
		}
	}
	total := values["MemTotal:"]
	if total == 0 {
		return 0
	}
	return 100 * (total - values["MemAvailable:"]) / total
}

func main() {
	var out status
	if data, err := os.ReadFile("/proc/loadavg"); err == nil {
		if f := strings.Fields(string(data)); len(f) > 0 {
			out.Load1, _ = strconv.ParseFloat(f[0], 64)
		}
	}
	if f, err := os.Open("/proc/meminfo"); err == nil {
		out.MemoryPercent = memoryPercent(f)
		f.Close()
	}
	var fs syscall.Statfs_t
	if syscall.Statfs("/", &fs) == nil && fs.Blocks > 0 {
		out.DiskPercent = 100 * float64(fs.Blocks-fs.Bfree) / float64(fs.Blocks)
	}
	json.NewEncoder(os.Stdout).Encode(out)
}
