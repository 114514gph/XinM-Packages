# XinM-Packages

XinM 应用商店的**包目录与发布仓库**。这里只放目录、清单、打包脚本和签名公钥；`.xmpkg` 安装包本体放 GitHub Releases，不进入 Git 历史。

状态：格式与工具已落地，仓库客户端（`XinM-Store`）尚未接入。

## 目录

```
catalog.json                 客户端读取的应用目录（由脚本生成）
apps/<app-id>/app.json       应用元数据
apps/<app-id>/releases/<ver>/manifest.json
schema/                      catalog / manifest JSON Schema
scripts/xmpkg.py             .xmpkg 打包、验签、检查、增量 diff
scripts/build_catalog.py     扫描 apps/ 生成 catalog.json
keys/                        签名公钥；私钥绝不入库
examples/hello/              格式验证样例
docs/FORMAT.md               包格式与安装约定
```

## 包格式

`.xmpkg` 是普通 ZIP，7-Zip / WinRAR 可直接打开：

```
manifest.json        元数据 + 每个文件的 size / sha256 / 64 KiB 分块
payload/             主程序与全部依赖，自包含
install.json         声明式安装动作（桌面文件、图标、入口）
signature.ed25519    manifest.json 的 Ed25519 签名（base64）
README.txt
```

不允许：安装时联网拉系统库、执行任意 shell、包内路径逃逸、符号链接。安装到 `/opt/xinm/apps/<id>/<version>/`，`current` 原子切换，旧版本保留可回滚。

## 打包

```bash
python3 scripts/xmpkg.py keygen --private keys/private.pem --public keys/public.pem
python3 scripts/xmpkg.py build \
  --source path/to/payload \
  --install path/to/install.json \
  --id org.example.app --name "Example" --version 1.0.0 \
  --arch x86_64 --entry bin/example \
  --private-key keys/private.pem \
  --out dist/org.example.app-1.0.0-x86_64.xmpkg
python3 scripts/xmpkg.py verify dist/*.xmpkg --public-key keys/public.pem
python3 scripts/xmpkg.py inspect dist/*.xmpkg
python3 scripts/xmpkg.py diff old.xmpkg new.xmpkg
```

`diff` 按文件 sha256 判断未变文件，按 64 KiB 分块 sha256 估算可复用字节；客户端只下载新增/变化部分。单个巨型二进制后续再叠加 `zstd --patch-from`。

## 发布

每个应用一个 Release，tag 为 `<app-id>-<version>`，资产命名 `<app-id>-<version>-<arch>.xmpkg`。发布后运行：

```bash
python3 scripts/build_catalog.py --root . --out catalog.json
```

私钥只放 CI secret 或维护者离线环境，客户端只内置公钥。

## 样例

`examples/hello/` 是格式验证样例，构建命令见 `docs/FORMAT.md`。它不是正式应用，也不代表 XinM 已具备 Linux 用户态运行能力。

## 许可

仓库代码 MIT；各应用遵循其上游许可证，`app.json` 与 `manifest.json` 必须标注。
