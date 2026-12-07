# 喜马拉雅创作者中心参考

## 账号能力边界

- 官方开放平台明确：个人开发者仅支持 H5 接入能力，不支持 API 接入，不能开发智能硬件应用。
- 开放平台的“音频批量上传”属于企业/商务合作能力，不适用于个人账号自动发布。
- 个人账号把音频发到自己的账号，实际路径是网页创作中心：`https://studio.ximalaya.com/`。
- 未实名时网页会要求认证；已实名后可通过“发布作品”上传音频。

## 登录

- 创作中心入口：`https://studio.ximalaya.com/`。
- 上传入口：`https://www.ximalaya.com/reform-upload/page/upload`，未登录会跳转到 `passport.ximalaya.com`。
- `login_ximalaya.py` 使用 Playwright 有头浏览器，等待页面离开 passport 或出现登录 Cookie 后保存 `storage_state` 到 `config/ximalaya_cookies.json`。
- 浏览器中需走系统代理环境变量 `HTTPS_PROXY` / `https_proxy`。
- 登录态会过期；过期后上传页跳回登录页，脚本自动降级到 `pending/`。

## 上传表单结构

上传控件位于 iframe：

- iframe URL 包含 `webCenter/upload`。
- 音频文件输入：`input[type=file][name=file]`。
- 上传完成后等待“上传成功”。

表单字段：

- 专辑选择：按钮 `button[aria-label="选择专辑"]`；选择目标专辑或“不进专辑”。
- 标题：`input[placeholder="请输入声音标题"]`。
- 分类：`.ant-select-selection`；若专辑分类为热点，会自动带出“热点”，否则从下拉项选择。
- AI 合成：`input[type=radio][value="true"]`；edge-tts 合成音频应勾选“是”。
- 简介：富文本 kindeditor；优先使用 `textarea:visible`，否则在 `.ke-edit-iframe` 的 body 中输入。
- 同意协议：`input[type=checkbox]`。
- 提交：`button[aria-label="确认发布"]`。

提交后 iframe 会 detach，这是正常现象。用新页面打开 `https://studio.ximalaya.com/opus`，在 `anchor-opus/opus` iframe 中点击“声音”标签，检查标题是否出现。

## 创建专辑

入口：`https://studio.ximalaya.com/createAlbum`。表单在 iframe `album/createFree`。

必填或关键字段：

- 专辑名称：`input#title`。
- 专辑分类：`.xui-select-input` → `.xui-select-options_item`，推荐“热点”。
- 封面：`input[type=file]`；上传后弹出裁剪框，点击 `button.anchor-cropper-bottom-surebtn`。
- 内容分类：点击“热点分类”标签后，在展开的 `.xui-tag1:visible` 中选择一个，例如“国际”。
- 热点分类标签：在第二个标签组中选择，例如“推荐”或“播客”（以页面实际必填提示为准）。
- 专辑卖点：`input#customTitle`。
- 专辑简介：富文本编辑器，同上传页。
- 协议：`input[type=checkbox]`。
- 提交：`button:has-text("确认创建")`。

提交失败时，页面会在字段附近显示“要先选择标签必填项哦（内容分类未选）”或“请为专辑加上卖点”等提示，按提示补齐即可。

## 移动声音到专辑

1. 在作品列表“声音”中找到目标声音，点击“编辑”。
2. 编辑页 URL 形如 `https://www.ximalaya.com/reform-upload/page/sound/edit/<track_id>`。
3. 在 iframe 中，第 2 个 `.ant-select-selection` 是“所属专辑”，选择目标专辑。
4. 点击“保 存”，回到作品列表核实“所属专辑”字段。
