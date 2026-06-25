# 桌宠 Desktop Pet

一个基于 DragonBones 骨骼动画的 Windows 桌面宠物，支持 AI 对话。

![demo](media/page.jpg)

## 目录结构

```
desktop_pet/
├── run.bat            ← 双击启动
├── setup.bat          ← 一键安装依赖
├── main.py            ← 主程序
├── dragonbones.py     ← DragonBones JSON 解析器
├── README.md
├── reminders.json     ← 提醒事项数据（自动生成）
└── assets/
    ├── hero_ske.json  ← 骨骼动画数据
    ├── hero_tex.json  ← 图集描述
    └── hero_tex.png   ← 图集贴图
```

## 快速开始

### 第一步：安装依赖
双击运行 `setup.bat`，或手动执行：
```bat
python -m pip install Pillow pywin32 openai pyinstaller
```

### 第二步：填入 AI Key（可选）
打开 `main.py`，找到顶部这行，填入智谱 AI 的 API Key：
```python
ZHIPU_API_KEY = "填入你的Key"
```
去 [open.bigmodel.cn](https://open.bigmodel.cn) 免费注册获取。

### 第三步：启动
双击 `run.bat`，或：
```bat
python main.py
```

## 功能

| 操作 | 效果 |
|---|---|
| 左键拖拽 | 移动桌宠 |
| 左键单击 | 触发 click 动画，打开 AI 对话框 |
| 鼠标在角色上左右晃动 | 触发 caress 动画 |
| 右键 | 菜单（外观设置 / 番茄钟 / 对话 / 退出）|
| 滚轮 | 缩放角色大小 |
| 长时间不操作 | 自动行走 → 提醒 → 睡眠 |

![demo](media/game.png)
![demo](media/luck.png)
## 动画列表

| 动画名 | 触发时机 |
|---|---|
| `idle` | 待机循环 |
| `walk` | 自动行走 |
| `click` | 单击角色 |
| `drag` | 拖拽时 |
| `caress` | 鼠标晃动 |
| `happy` | 完成待办 / 番茄钟结束 |
| `remind` | 长时间不操作提醒 |
| `sleep` | 超长时间不操作 |
| `wake` | 唤醒 |

## 依赖

| 库 | 用途 |
|---|---|
| Pillow | 图片处理、骨骼动画渲染 |
| pywin32 | Windows 透明窗口、置顶 |
| openai | AI 对话（兼容智谱 GLM） |
| PyInstaller | 打包为 .exe |
| tkinter | 窗口 UI（Python 内置）|

## 打包为 .exe

```bat
pyinstaller --noconsole --onefile main.py
```

打包后 `dist/main.exe` 可独立运行，无需 Python 环境。

## DragonBones 资源替换

1. 用 DragonBones Pro 5.x 制作骨骼动画
2. 导出格式选 **DragonBones JSON**
3. 将导出的三个文件放入 `assets/`，重命名为：
   - `hero_ske.json`
   - `hero_tex.json`
   - `hero_tex.png`
![demo](assets/hero_tex.png)
© 2026 XuPandeng 版权所有
角色设计及美术资源为作者原创，未经授权不得用于商业用途。
代码部分遵循 MIT 协议，美术资源遵循 CC BY-NC 4.0 协议。
使用请注明出处。
