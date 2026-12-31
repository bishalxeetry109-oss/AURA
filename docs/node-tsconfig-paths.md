# tsconfig Path Aliases in Node Debugging

The Node debug bridge now detects the nearest `tsconfig.json` above the target
TypeScript file and passes it to loaders:

- `TS_NODE_PROJECT` is set for both native TypeScript and tsx launches.
- `TSX_TSCONFIG_PATH` is set so the tsx loader resolves `compilerOptions.paths`
  aliases (for example `@/utils`) the same way the project does.
- When the project has the `tsconfig-paths` package installed and is not using
  the tsx loader, the bridge adds `--require tsconfig-paths/register`.

Implementation: `findTsconfig()` and launch setup in
`src/aura/core/node_debug_bridge.js`. Existing Node debugger tests remain
green (`tests/ui/test_node_debugger.py`).
