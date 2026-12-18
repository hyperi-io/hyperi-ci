# Go CI guide

The simplest of the four language handlers - Go's toolchain does most of the
work, and there is no registry-publish step beyond the module proxy.

## Stages

| Stage | Tools |
|---|---|
| quality | `gofmt`, `go vet`, `golangci-lint`, `gosec`, `govulncheck` |
| test | `go test -race -cover` |
| build | `go build` (multi-target cross-compile, CGO supported) |
| publish | go module proxy (automatic on tag) + `gh release upload` for binaries |

```mermaid
flowchart LR
    accTitle: L4 Detail -- Go pipeline
    accDescr: Quality runs vet, golangci-lint, gosec and govulncheck. Test runs go test with race and coverage, build compiles natively per arch, and a release tags for the Go proxy and uploads binaries to GitHub Releases.
    Q["quality<br/>vet, golangci-lint, gosec, govulncheck"] --> T["test<br/>go test -race -cover"]
    T --> B["build<br/>go build (native per arch)"]
    B --> R["tag: go-proxy fetches by tag<br/>+ binaries to GH Releases"]
    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
```

*Figure 1. L4 Detail -- Go pipeline.* Up: [L3 Components -- CI run](../flow.md).

## Notes

- **No registry push.** The Go module proxy serves modules by git tag - the tag
  is the release. The handler additionally uploads compiled binaries to
  GitHub Releases (and R2 for GA binaries), same as Rust.
- **Cross-compile is native, not `GOOS`/`GOARCH` from one host.** Multi-arch
  builds run on native runners per architecture (see
  [runtime/RUNNERS.md](../runtime/runners.md)); CGO builds need the native
  toolchain anyway.
- **Binary naming** follows the unified convention shared with Rust:
  `{name}-{os}-{arch}`, version carried in the download path, not the filename.
  See [flow.md](../flow.md) section 7.
