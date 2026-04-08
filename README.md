# canvas-agent-chat-skill

一个对外复用的 Claude/Codex skill，用来调用运行中的 Canvas Agent `POST /chat` 接口。

它适合让其他智能体把复杂任务委托给 Canvas Agent，而不是在本地自己完成。典型场景包括：

- 工作流模板分析
- 临时模板批次执行问答
- 九宫格分镜与图生视频创作链
- 结构化人机问答续接

## 仓库结构

```text
.
├── SKILL.md
└── scripts/
    └── post_chat.py
```

## 能力说明

这个 skill 会调用外部 Canvas Agent 的 `/chat` 接口，并统一输出以下三种状态：

- `completed`
  说明已经拿到最终回答
- `question_required`
  说明 Canvas Agent 在本轮执行中发回了结构化问题，需要外部调用方继续回填 `question_response`
- `failed`
  说明请求失败或入参不合法

它支持两种调用模式：

- 非流式：直接读取 `/chat` 最终 JSON
- 流式：解析 SSE，并在收到 `ask_user_question` 时返回结构化问题

## 依赖

- Python 3.10+
- `httpx`

安装示例：

```bash
python -m pip install httpx
```

## 运行前提

你需要先有一个可访问的 Canvas Agent 服务。

默认地址是：

- `http://122.51.80.158:8003/`

如果你的服务部署在别处，也可以通过 `base_url` 或环境变量覆盖。

同时需要一个合法的 `/chat` token。

## 输入参数

脚本读取一个 JSON 对象作为唯一命令行参数。

支持字段：

- `prompt`
- `message`
- `image_url`
- `agent`
- `session_id`
- `token`
- `question_response`
- `stream`
- `include_trace`
- `base_url`
- `timeout_seconds`

说明：

- `prompt` 优先于 `message`
- 如果是续接结构化问答，也可以不传 `prompt`，改为传 `question_response.original_text`
- `token` 如果不显式传，会回退读取环境变量 `CANVAS_AGENT_CHAT_TOKEN`

## 环境变量

- `CANVAS_AGENT_CHAT_BASE_URL`
- `CANVAS_AGENT_CHAT_TOKEN`
- `CANVAS_AGENT_CHAT_TIMEOUT_SECONDS`

## 最小示例

### 1. 普通问答

```bash
python scripts/post_chat.py '{
  "prompt": "分析 template_id=xxx 的模板注释和可修改节点",
  "token": "YOUR_TOKEN",
  "base_url": "http://122.51.80.158:8003/"
}'
```

返回示例：

```json
{
  "status": "completed",
  "agent": "team",
  "session_id": "8b6e0f6a-0f0d-4bb1-bf2a-53b7355f3f65",
  "message": "这是模板分析结果..."
}
```

### 2. 流式模式，接住结构化问题

```bash
python scripts/post_chat.py '{
  "prompt": "帮我做一个图生视频方案",
  "token": "YOUR_TOKEN",
  "base_url": "http://122.51.80.158:8003/",
  "stream": true
}'
```

如果 Canvas Agent 在执行过程中发回表单问题，返回可能是：

```json
{
  "status": "question_required",
  "agent": "team",
  "session_id": "8b6e0f6a-0f0d-4bb1-bf2a-53b7355f3f65",
  "message": "请先回答这个表单。",
  "question_set": {
    "question_set_id": "simple-media-route",
    "title": "请选择处理方式",
    "questions": []
  }
}
```

### 3. 回填结构化答案继续执行

```bash
python scripts/post_chat.py '{
  "token": "YOUR_TOKEN",
  "base_url": "http://122.51.80.158:8003/",
  "session_id": "8b6e0f6a-0f0d-4bb1-bf2a-53b7355f3f65",
  "question_response": {
    "question_set_id": "simple-media-route",
    "answers": {
      "route_strategy": "direct_generate"
    },
    "original_text": "帮我做一个图生视频方案"
  }
}'
```

## `question_response` 结构

推荐格式：

```json
{
  "question_set_id": "storyboard-review",
  "answers": {
    "overall_verdict": "approved"
  },
  "original_text": "继续这个创作流程"
}
```

## 返回字段

### `completed`

```json
{
  "status": "completed",
  "agent": "team",
  "session_id": "uuid",
  "message": "..."
}
```

### `question_required`

```json
{
  "status": "question_required",
  "agent": "team",
  "session_id": "uuid",
  "message": "...",
  "question_set": {
    "question_set_id": "...",
    "title": "...",
    "questions": []
  }
}
```

### `failed`

```json
{
  "status": "failed",
  "agent": "team",
  "session_id": "",
  "error": "..."
}
```

## 设计取舍

- 这是“对外复用 skill”，不是给 Canvas Agent 内部自己调用自己的包装层
- `stream=true` 时，脚本只提取关键交互结果，不试图完整复刻前端 UI
- `include_trace=true` 时，会额外返回原始 SSE 事件列表，方便外部调用方调试

## 适合集成到哪里

- 其他 Claude/Codex skill
- 自动化编排系统
- 需要把任务转交给 Canvas Agent 的外部 agent
- 需要接住 Canvas Agent 结构化问答中间态的服务
