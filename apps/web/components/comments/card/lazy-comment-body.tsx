/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { ReactNode } from "react";
import { useEffect, useMemo, useRef, useState } from "react";

type Props = {
  /** The comment's stored HTML; only its plain text is shown until the editor mounts. */
  html: string;
  children: ReactNode;
};

/** Plain text of stored comment HTML. DOMParser runs no scripts and only textContent is used, so nothing is injected. */
function plainText(html: string) {
  if (!html) return "";
  try {
    return new DOMParser().parseFromString(html, "text/html").body.textContent ?? "";
  } catch {
    return "";
  }
}

/**
 * Fork: a read-only comment builds a full rich-text editor (all extensions) when it mounts. A work item with many
 * comments built them all at once when the side panel opened, which stalled the page for 100-250 ms after every
 * switch. Comments now show as plain text and get their editor once they come near the screen; after that the
 * editor stays.
 */
export function LazyCommentBody({ html, children }: Props) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(typeof IntersectionObserver === "undefined");
  const text = useMemo(() => (visible ? "" : plainText(html)), [html, visible]);

  useEffect(() => {
    if (visible || !ref.current) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { rootMargin: "400px 0px" }
    );
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [visible]);

  if (visible) return <>{children}</>;
  return (
    <div ref={ref} className="text-body-sm-regular break-words whitespace-pre-line text-primary">
      {text || " "}
    </div>
  );
}
