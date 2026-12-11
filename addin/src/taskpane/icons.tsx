// Decorative inline icons. Presentation attributes only (no style attributes), so the CSP's
// style-src 'self' is not involved. Each icon is hidden from assistive technology; the control that
// holds it carries the accessible name.

export function RefreshIcon() {
  return (
    <svg className="icon" viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" focusable="false">
      <path
        d="M16 10a6 6 0 1 1-1.76-4.24M16 3.5V6.5H13"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function BackIcon() {
  return (
    <svg className="icon icon-sm" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">
      <path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}
