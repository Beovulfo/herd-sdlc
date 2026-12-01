package gtfs

import (
	"bufio"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
)

// table is one CSV file being read row by row; fields are addressed by header name.
type table struct {
	r    *csv.Reader
	cols map[string]int
	rec  []string
}

// get returns the trimmed value of column col, or "" if the column or value is absent.
func (t *table) get(col string) string {
	i, ok := t.cols[col]
	if !ok || i >= len(t.rec) {
		return ""
	}
	return strings.TrimSpace(t.rec[i])
}

// readTable calls fn for every row of dir/name. A missing optional file is skipped.
func readTable(dir, name string, required bool, fn func(t *table) error) error {
	f, err := os.Open(filepath.Join(dir, name))
	if err != nil {
		if os.IsNotExist(err) && !required {
			return nil
		}
		return fmt.Errorf("%s: %w", name, err)
	}
	defer f.Close()

	r := csv.NewReader(bufio.NewReaderSize(f, 1<<20))
	r.ReuseRecord = true
	r.FieldsPerRecord = -1
	r.LazyQuotes = true
	hdr, err := r.Read()
	if err != nil {
		if errors.Is(err, io.EOF) {
			return nil
		}
		return fmt.Errorf("%s: reading header: %w", name, err)
	}
	t := &table{r: r, cols: make(map[string]int, len(hdr))}
	for i, h := range hdr {
		h = strings.TrimSpace(strings.TrimPrefix(h, "\ufeff"))
		if _, dup := t.cols[h]; !dup {
			t.cols[h] = i
		}
	}
	line := 1
	for {
		rec, err := r.Read()
		if errors.Is(err, io.EOF) {
			return nil
		}
		if err != nil {
			return fmt.Errorf("%s line %d: %w", name, line+1, err)
		}
		line++
		t.rec = rec
		if err := fn(t); err != nil {
			return fmt.Errorf("%s line %d: %w", name, line, err)
		}
	}
}
