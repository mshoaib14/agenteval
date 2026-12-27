"use client";

import type { ReactNode } from "react";

import { Button } from "./ui/button";
import { DialogActions } from "./ui/dialog";
import { CopyButton } from "./ui/display";

/** A credential that the API returns a single time. */
export function SecretOnce({
  value,
  children,
  onDone,
}: {
  value: string;
  children: ReactNode;
  onDone: () => void;
}) {
  return (
    <div className="space-y-4">
      <p>{children}</p>
      <div className="flex items-center gap-2 rounded-md bg-panel p-2 pl-3">
        <code className="min-w-0 flex-1 text-[12.5px] break-all">{value}</code>
        <CopyButton text={value} />
      </div>
      <DialogActions>
        <Button variant="primary" onClick={onDone}>
          Done
        </Button>
      </DialogActions>
    </div>
  );
}
