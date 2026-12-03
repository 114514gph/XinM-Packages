# .xmpkg 格式

## ZIP 结构

| 路径 | 必需 | 说明 |
|---|---|---|
| `manifest.json` | 是 | UTF-8 JSON，签名对象 |
| `payload/` | 是 | 应用文件树 |
| `install.json` | 是 | 声明式安装动作 |
| `signature.ed25519` | 是 | manifest 的 Ed25519 签名，base64 单行 |
| `README.txt` | 否 | 人读说明 |

`payload/` 内不得出现绝对路径、`..`、符号链接；`manifest.files` 必须与实际 payload 完全一致。

## manifest.json

```json
{
  "schema": 1,
  "id": "org.example.app",
  "name": "Example",
  "version": "1.0.0",
  "arch": ["x86_64"],
  "entry": "bin/example",
  "summary": "",
  "description": "",
  "homepage": "",
  "license": "MIT",
  "created_at": "2026-12-03T00:00:00+00:00",
  "files": [
    {
      "path": "bin/example",
      "size": 812345,
      "sha256": "...",
      "mode": 493,
      "chunks": [{"off": 0, "len": 65536, "sha256": "..."}]
    }
  ]
}
```

签名计算：对 `manifest.json` 做 `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)` 后 UTF-8 编码，Ed25519 签名，base64 写入 `signature.ed25519`。

## install.json

只允许声明式字段：

```json
{
  "schema": 1,
  "id": "org.example.app",
  "desktop": {
    "name": "Example",
    "exec": "bin/example",
    "icon": "icons/example.png",
    "categories": ["Utility"]
  },
  "icons": [{"source": "icons/example.png", "name": "org.example.app"}]
}
```

客户端不得把 `exec` 当 shell 字符串执行；按 argv 拆分或直接 exec。

## 安装布局

- 系统应用：`/opt/xinm/apps/<id>/<version>/`
- 用户应用：`~/Applications/<id>/<version>/`
- `current` 指向当前版本；切换用 rename，不原地覆盖
- 用户数据：`~/.local/share/<id>/`，卸载默认保留

## 增量

1. 对比旧/新 manifest 的路径与整文件 sha256。
2. 未变文件跳过。
3. 变化文件按 64 KiB 分块，按块 sha256 取差集。
4. 下载缺失块后在临时目录重组，校验整文件 sha256。
5. 验签后原子切换。
