# 多场景演示工程

本工程延续上一课的数据链路：先读取 `workspace/video-spec.md`，再生成多场景
JSON，最后让三个手工制作的 Sub-composition 消费各自的实例变量。

```text
../video-spec.md
  → scripts/build_multiscene_data.py
  → data/scenes.json
  → templates/index.template.html
  → index.html
  → compositions/scene-*.html
```

`index.html` 是构建产物，不直接修改。人工维护的是总时间轴模板和三个场景的
布局、样式、局部动画；标题、说明、口播、视觉提示、动画提示、时长与全局开始时间
都来自 JSON。

## 时间窗口

```text
scene-01：0s～4s
scene-02：4s～8s
scene-03：8s～12s
```

当前 VideoSpec 的前三幕都是 4 秒，因此得到下面的窗口。修改 MD 中的时长后，
`npm run prepare` 会重新累计 `data-start` 和总时长。

每个场景内部都只使用局部 `0s～sceneDuration`。例如当前 `scene-02` 局部
`0.2s` 对应全局 `4.2s`。

## 运行

```bash
npm run prepare
npm run check
npm run timeline
npm run snapshot
npm run dev
npm run render
```

渲染结果写入 `output/multiscene-preview.mp4`。
