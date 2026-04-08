---
name: canvas-agent-chat-skill
description: Call a local or remote Canvas Agent `/chat` API and return either the final answer or a structured `question_required` payload. Use this whenever another agent should delegate work into Canvas Agent's multi-agent workflow, especially for workflow template analysis, creative storyboard/video generation, structured human-in-the-loop follow-up, or any task that should be executed by the external Canvas Agent service instead of being solved locally.
version: 1.0.0
allowed-tools: Read, Write
user-invocable: false
---

# Canvas Agent Chat Skill

当其他智能体需要把任务委托给独立运行的 Canvas Agent 服务时，使用这个 skill。

它不是本仓库内部 `MainBrain` 的自调用封装，而是一个对外复用的 HTTP skill。典型用途是：

- 其他智能体想调用 Canvas Agent 的 `/chat`
- 需要复用 Canvas Agent 的多智能体编排能力
- 需要让外部调用方获得最终回答，或拿到 `question_required` 结构化交互问题
- 需要续接同一个 `session_id`
- 需要把上一次表单回答通过 `question_response` 回填给 Canvas Agent

## 适用场景

- 工作流模板分析
- 临时模板批次执行问答
- 九宫格分镜 / 图生视频创作链
- 让外部 agent 把复杂任务转给 Canvas Agent
- 让外部 agent 接住 Canvas Agent 发回的结构化问题，再继续下一轮调用

## 接口概览

- 默认调用：`POST {base_url}/chat`
- 默认基地址：`http://122.51.80.158:8003/`
- 默认 agent：`team`
- 支持两种模式：
  - 非流式：直接取最终 JSON 返回
  - 流式：解析 SSE；当出现 `ask_user_question` 事件时，返回结构化问题

## 使用规则

- 必须提供：
  - `token`
  - `prompt` 或 `question_response.original_text`
- `image_url` 可选，支持字符串或字符串数组
- `question_response` 可选，用于回填上一次结构化问答答案
- 如需续接上下文，应显式传入 `session_id`
- 如需保留工具 / 子智能体轨迹，可设置 `include_trace=true`
- 当 `stream=true` 时，脚本会解析 SSE：
  - 收集 `message`
  - 识别 `ask_user_question`
  - 记录 `done`
- 如果收到 `ask_user_question`，脚本返回：
  - `status=question_required`
  - `question_set`
  - `message`
  - `session_id`
- 如果请求成功且没有交互问题，脚本返回：
  - `status=completed`
  - `message`
  - `session_id`
  - `agent`
- 如果 HTTP 请求失败或入参不合法，脚本返回：
  - `status=failed`
  - `error`

## 输入参数

- `prompt`: 当前轮用户任务
- `message`: 兼容旧字段；未提供 `prompt` 时可替代
- `image_url`: 单个图片 URL 或图片 URL 数组
- `agent`: 可选，默认 `team`
- `session_id`: 可选，会话续接 ID
- `token`: 必填，Canvas Agent `/chat` 鉴权 token
- `question_response`: 可选，结构化表单回填对象
- `stream`: 可选，默认 `false`
- `include_trace`: 可选，默认 `false`
- `base_url`: 可选，覆盖默认 Canvas Agent 地址
- `timeout_seconds`: 可选，请求超时秒数

## `question_response` 结构

```json
{
  "question_set_id": "storyboard-review",
  "answers": {
    "overall_verdict": "approved"
  },
  "original_text": "继续这个创作流程"
}
```

说明：

- `question_set_id` 和 `answers` 会原样传给 `/chat`
- `original_text` 用于在没有新 `prompt` 时续接原任务

## 输出格式

### 成功完成

```json
{
  "status": "completed",
  "agent": "team",
  "session_id": "uuid",
  "message": "..."
}
```

### 需要用户回答结构化问题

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

### 失败

```json
{
  "status": "failed",
  "agent": "team",
  "session_id": "",
  "error": "..."
}
```

## 环境变量

- `CANVAS_AGENT_CHAT_BASE_URL`
- `CANVAS_AGENT_CHAT_TOKEN`
- `CANVAS_AGENT_CHAT_TIMEOUT_SECONDS`

说明：

- 显式入参优先级高于环境变量
- 如未传 `base_url`，默认回退到 `CANVAS_AGENT_CHAT_BASE_URL`，再回退到 `http://122.51.80.158:8003/`
- 如未传 `token`，会尝试读取 `CANVAS_AGENT_CHAT_TOKEN`

## 可用脚本

- `scripts/post_chat.py`
