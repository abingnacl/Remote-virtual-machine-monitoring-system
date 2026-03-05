# VMware虚拟机监控系统配置说明

## 配置步骤

1. 复制 `.env.example` 文件并重命名为 `.env`
2. 修改以下配置项：

### VMware服务器配置
- `VMWARE_HOST`: VMware服务器的IP地址（例如：192.168.1.100）
- `VMWARE_USER`: VMware登录用户名（通常是root）
- `VMWARE_PASSWORD`: VMware登录密码
- `VMWARE_PORT`: VMware API端口（默认443）

### Flask Web服务配置
- `FLASK_HOST`: Web服务监听地址（0.0.0.0表示所有网卡）
- `FLASK_PORT`: Web服务端口（默认5000）
- `FLASK_DEBUG`: 是否开启调试模式（生产环境应设为False）

### 页面刷新配置
- `AUTO_REFRESH_INTERVAL`: 自动刷新间隔（单位：秒，默认30秒）

## 示例配置

```
VMWARE_HOST=192.168.1.100
VMWARE_USER=root
VMWARE_PASSWORD=MySecurePassword123
VMWARE_PORT=443

FLASK_HOST=0.0.0.0
FLASK_PORT=5000
FLASK_DEBUG=True

AUTO_REFRESH_INTERVAL=30
```

## 安全提示

⚠️ **重要**: 不要将 `.env` 文件提交到版本控制系统中！
该文件已添加到 `.gitignore` 中以防止意外提交。
