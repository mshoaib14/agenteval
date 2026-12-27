"use client";

import Editor, { loader } from "@monaco-editor/react";
import { useTheme } from "next-themes";

import { Skeleton } from "./ui/display";

// Served from our own origin by scripts/copy-monaco.mjs.
loader.config({ paths: { vs: "/monaco/vs" } });

interface Props {
  value: string;
  onChange?: (value: string) => void;
  label: string;
  language?: "json" | "yaml" | "markdown";
  height?: number;
}

export function CodeEditor({ value, onChange, label, language = "json", height = 260 }: Props) {
  const { resolvedTheme } = useTheme();
  return (
    <div className="overflow-hidden rounded-md border border-line-strong" style={{ height }}>
      <Editor
        value={value}
        language={language}
        theme={resolvedTheme === "dark" ? "vs-dark" : "light"}
        onChange={(next) => onChange?.(next ?? "")}
        loading={<Skeleton className="h-full w-full" />}
        options={{
          ariaLabel: label,
          readOnly: !onChange,
          minimap: { enabled: false },
          fontFamily: "JetBrains Mono Variable, monospace",
          fontSize: 12.5,
          lineNumbersMinChars: 3,
          scrollBeyondLastLine: false,
          automaticLayout: true,
          tabSize: 2,
          wordWrap: "on",
          // Tab moves focus on, so keyboard users are not trapped in the editor.
          tabFocusMode: true,
          padding: { top: 8, bottom: 8 },
        }}
      />
    </div>
  );
}
