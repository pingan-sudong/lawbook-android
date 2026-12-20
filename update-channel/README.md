# 更新通道使用说明

App 通过一个静态 JSON 文件检查新版本，不需要服务器，GitHub / Gitee / 对象存储都能用。

## 1. 发布 APK

把 `中国法律手册-v1.1.0.apk` 上传到任意可直链下载的位置，例如：

- GitHub Releases：`https://github.com/pingan-sudong/lawbook-android/releases/download/v1.1.0/中国法律手册-v1.1.0.apk`
- Gitee Release、阿里云 OSS、腾讯云 COS 等也可以（必须是 https 直链）。

## 2. 修改 version.json

```json
{
  "versionCode": 2,
  "versionName": "1.1.0",
  "changelog": "1. 新增法规收藏\n2. 修复 PDF 导出的分页问题",
  "apkUrl": "https://github.com/pingan-sudong/lawbook-android/releases/download/v1.1.0/中国法律手册-v1.1.0.apk",
  "force": false
}
```

- `versionCode` 必须大于旧版本（当前 1），否则不会提示更新。
- `force: true` 时弹窗不能取消，适合必须升级的版本。
- `changelog` 支持换行。

## 3. 让 App 找到它

两种方式：

1. 把 version.json 放到可访问的 https 地址，在 App「设置 → 更新通道」里填入该地址并保存。
2. 或者直接改代码里的默认地址：`app/src/main/java/com/lawbook/android/App.java` 的 `DEFAULT_UPDATE_URL`，重新打包。这样用户安装后无需配置。

GitHub raw 地址示例：

```
https://raw.githubusercontent.com/pingan-sudong/lawbook-android/main/update-channel/version.json
```

## 4. 注意

- 新 APK 必须用**同一个 keystore**签名（`keystore/lawbook.jks`），否则系统会拒绝覆盖安装。
- 用户首次安装时需要允许「安装未知应用」；App 已声明 `REQUEST_INSTALL_PACKAGES` 权限。
- 下载完成后，通知栏会提示安装；部分系统限制后台拉起安装界面，点通知即可。
