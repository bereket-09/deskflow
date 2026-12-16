/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useCallback, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ConfirmDialog } from "@plane/blocks/dialog";
import type { TConfirmDialogVariant } from "@plane/blocks/dialog";

export type TConfirmOptions = {
  title: string;
  content: ReactNode;
  /** Confirm button copy. Defaults to the dialog's own label. */
  confirmText?: string;
  variant?: TConfirmDialogVariant;
};

/**
 * Fork: an in-app replacement for `window.confirm`. Render `dialog` once, then
 * `if (!(await confirm({ title, content }))) return;`.
 */
export function useConfirm() {
  const [options, setOptions] = useState<TConfirmOptions | null>(null);
  const resolver = useRef<((ok: boolean) => void) | null>(null);

  const settle = useCallback((ok: boolean) => {
    resolver.current?.(ok);
    resolver.current = null;
    setOptions(null);
  }, []);

  const confirm = useCallback((next: TConfirmOptions) => {
    resolver.current?.(false);
    setOptions(next);
    return new Promise<boolean>((resolve) => {
      resolver.current = resolve;
    });
  }, []);

  const dialog = (
    <ConfirmDialog
      isOpen={options !== null}
      title={options?.title ?? ""}
      content={options?.content ?? ""}
      variant={options?.variant ?? "danger"}
      isSubmitting={false}
      primaryButtonText={options?.confirmText ? { default: options.confirmText } : undefined}
      handleClose={() => settle(false)}
      handleSubmit={() => settle(true)}
    />
  );

  return { confirm, dialog };
}
