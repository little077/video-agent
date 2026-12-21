# Video Project Build Report

## Input
- video-spec.md
- title: 斗界与神君杜姆：最后一场改写
- aspect_ratio: 9:16 (1080×1920)
- fps: 30
- estimated_duration_second: 48s

## Scenes
- scene-01: compositions/scene-01.html, start=0s, duration=9s
- scene-02: compositions/scene-02.html, start=9s, duration=7s
- scene-03: compositions/scene-03.html, start=16s, duration=7s
- scene-04: compositions/scene-04.html, start=23s, duration=9s
- scene-05: compositions/scene-05.html, start=32s, duration=10s
- scene-06: compositions/scene-06.html, start=42s, duration=6s

Total duration: 9 + 7 + 7 + 9 + 10 + 6 = 48s
video-root: data-duration=48s, data-composition-id="video-root"

## Files
- index.html
- package.json
- hyperframes.json
- meta.json
- .gitignore
- build-report.md
- compositions/scene-01.html
- compositions/scene-02.html
- compositions/scene-03.html
- compositions/scene-04.html
- compositions/scene-05.html
- compositions/scene-06.html

## Composition Contract Notes
- index.html 是 Standalone Composition，不使用 `<template>`，画布 1080×1920。
- 根节点 `<main id="root" data-composition-id="video-root" data-duration="48">`。
- 6 个挂载节点的 ID 与 `data-composition-id` 与场景 ID 一致，`data-composition-src="compositions/<scene-id>.html"`，`data-start` 为累计开始时间，`data-track-index="1"`，`data-width="1080"`，`data-height="1920"`。
- 顶层只创建一个 `gsap.timeline({ paused: true })` 并注册到 `window.__timelines["video-root"]`，未手动拼接子场景时间轴。
- 每个场景文件是 Sub-composition，使用 `<template>` 包裹 `<style>`、DOM 与 `<script>`，根节点 `id="root"`，`data-duration` 等于该幕时长，时间轴注册键与场景 ID 一致。
- 每幕包含完整 narration 与 text_elements 中的全部文字，未生成音频、字幕、图片、网络素材或渲染输出。

## Not Executed by Agent
- HyperFrames check
- preview
- snapshot
- render

本报告仅记录生成的文件与时间轴契约，未执行任何 CLI、预览、检查或渲染动作。
