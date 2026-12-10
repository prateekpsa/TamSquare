import type { ReactNode } from "react";
import { isSafeHttpUrl, openExternal } from "../office/host";

/**
 * A link that opens in the user's browser. Office hosts that support OpenBrowserWindowApi get
 * Office.context.ui.openBrowserWindow; elsewhere the anchor's target=_blank applies.
 */
export function ExternalLink({ href, children, label }: { href: string | null; children: ReactNode; label?: string }) {
  if (!isSafeHttpUrl(href)) return <span>{children}</span>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={label}
      onClick={(event) => {
        event.preventDefault();
        openExternal(href);
      }}
    >
      {children}
      <span className="visually-hidden"> (opens in a new window)</span>
    </a>
  );
}
