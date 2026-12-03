# 签名密钥

- `public.pem` 可以入库，客户端内置。
- `private.pem` / `test-private.pem` 绝不入库；只放 CI secret 或离线维护机。
- 本目录当前只放 `README.md`，正式公钥在首次发布时生成并提交。
