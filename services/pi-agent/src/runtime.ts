/**
 * 运行时装配：模型 + streamFn + 工具，供各 Agent 复用。
 */
import type { Config } from "./config.js";
import { buildModels, getMainModel } from "./providers.js";
import { buildTools } from "./tools.js";
import type { AgentRuntime } from "./agents.js";

export interface Runtime {
  runtime: AgentRuntime;
  tools: AgentRuntime["tools"];
}

export function buildRuntime(config: Config): Runtime {
  const models = buildModels(config);
  const model = getMainModel(models, config);
  const tools = buildTools(config);
  return {
    runtime: {
      model,
      streamFn: process.env.OPSPILOT_LOCAL_MODEL
        ? (model: Parameters<typeof models.streamSimple>[0], context: Parameters<typeof models.streamSimple>[1], options: Parameters<typeof models.streamSimple>[2]) =>
            models.streamSimple(model, context, { ...options, apiKey:"ollama", temperature:0, maxTokens:640 })
        : models.streamSimple.bind(models),
      tools,
    },
    tools,
  };
}
