export const PROJECT_TYPES = ["llm_app", "rag_app", "agent", "multi_agent", "mcp_app", "custom"] as const;
export const CATEGORIES = [
  "general",
  "rag",
  "tool_calling",
  "structured_output",
  "support",
  "mcp",
  "security",
] as const;
export const ENVIRONMENTS = ["development", "staging", "production"] as const;
export const EFFORTS = ["low", "medium", "high", "xhigh", "max"] as const;
export const SEVERITIES = ["critical", "high", "medium", "low", "informational"] as const;
export const REFERENCE_MODELS = ["reference-small", "reference-large"];
export const PAGE_SIZE = 25;
