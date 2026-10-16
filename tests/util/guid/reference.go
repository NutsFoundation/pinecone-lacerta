// Run from pinecone-lupus/pinecone: go run <absolute-path-to-this-file>
package main

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"time"

	"github.com/NutsFoundation/pinecone-lupus/pinecone/util/guid/arch"
	"github.com/NutsFoundation/pinecone-lupus/pinecone/util/guid/core"
)

type fixedWorker int64

func (worker fixedWorker) AssignWorkerId() int64 { return int64(worker) }

func main() {
	time.Local = time.UTC
	uuids := []map[string]any{}
	for _, raw := range []string{
		"00000000-0000-0000-0000-000000000000",
		"019e62b9-62c0-7e08-a9a7-f2df92900001",
		"00112233-4455-6677-8899-aabbccddeeff",
		"ffffffff-ffff-ffff-ffff-ffffffffffff",
	} {
		guid, err := core.NewUUIDGUIDFromString(raw)
		if err != nil {
			panic(err)
		}
		uuids = append(uuids, map[string]any{
			"text": guid.String(), "be": hex.EncodeToString(guid.BytesBE()),
			"le": hex.EncodeToString(guid.BytesLE()), "hash": guid.HashCode64(),
			"int64": guid.Int64(), "high": guid.High64(), "low": guid.Low64(),
		})
	}
	i64s := []map[string]any{}
	for _, raw := range []int64{0, 1, -1, -9223372036854775808, 9223372036854775807, 34360082439, 51539607552} {
		guid := arch.NewGUID64(raw)
		i64s = append(i64s, map[string]any{
			"int64": raw, "text": guid.String(), "be": hex.EncodeToString(guid.BytesBE()),
			"le": hex.EncodeToString(guid.BytesLE()), "hash": guid.HashCode64(),
			"delta": guid.DeltaSeconds(), "worker": guid.WorkerId(), "sequence": guid.Sequence(),
		})
	}
	parses := []map[string]any{}
	for _, raw := range []string{
		"0000002-00002a-0007", " 1-2-3", "1- 2- 3", "1 -2-3", "1-2-3trailing",
		"-1-2-3", "+1-+2-+3", "0x1-2-3", "1-2-0x3", "1-2-3_4", "1-2-3\n",
		"\n1-2-3", "1-\n2-3", "1-2", "8000000000000000-2-3", "1--2-3",
	} {
		guid, err := arch.ParseGUID64(raw)
		row := map[string]any{"input": raw, "valid": err == nil}
		if err == nil {
			row["int64"] = guid.Int64()
		}
		parses = append(parses, row)
	}
	allocations := []map[string]any{}
	for _, layout := range [][3]int{{28, 22, 13}, {29, 21, 13}, {40, 21, 2}} {
		bits := core.NewBitsAllocator(layout[0], layout[1], layout[2])
		allocator := core.NewDefaultGuid64Allocator(fixedWorker(42), core.WithTimeBits(layout[0]), core.WithWorkerBits(layout[1]), core.WithSeqBits(layout[2]))
		value := bits.Allocate(1, 42, 3)
		var explanation map[string]string
		if err := json.Unmarshal([]byte(allocator.Explain(value)), &explanation); err != nil {
			panic(err)
		}
		allocations = append(allocations, map[string]any{
			"layout": layout, "delta": 1, "worker": 42, "sequence": 3, "int64": value,
			"explainUTC": explanation,
		})
	}
	result := map[string]any{"uuid": uuids, "i64": i64s, "parse64": parses, "allocations": allocations}
	if len(os.Args) == 2 {
		checkFixture(os.Args[1], result)
		return
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		panic(err)
	}
}

func checkFixture(path string, actual map[string]any) {
	file, err := os.Open(path)
	if err != nil {
		panic(err)
	}
	defer file.Close()
	decoder := json.NewDecoder(file)
	decoder.UseNumber()
	var expected map[string]any
	if err := decoder.Decode(&expected); err != nil {
		panic(err)
	}
	want, err := json.Marshal(expected)
	if err != nil {
		panic(err)
	}
	got, err := json.Marshal(actual)
	if err != nil {
		panic(err)
	}
	if !bytes.Equal(want, got) {
		panic("Go reference vectors differ from fixture")
	}
	fmt.Println("Go reference vectors match fixture")
}
