/* eslint-disable no-undef */
// Content-Security-Policy and security headers for the add-in host (security.md §8).
// The host serves static files (task pane, custom functions script, functions.json); Django does
// not serve them. webpack.config.js uses this file for the <meta> policy in taskpane.html and for the
// dev-server headers; the production static host must send the same set (see addin/README.md).

const OFFICE_JS_HOST = "https://appsforoffice.microsoft.com";

// Pages that may frame the add-in (Excel on the web and the sites that embed it). Excel desktop
// does not frame the page, so this list only matters on the web. Never use `*`.
const OFFICE_FRAME_ANCESTORS = [
  "https://*.officeapps.live.com",
  "https://*.office.com",
  "https://*.office365.com",
  "https://*.microsoft365.com",
  "https://*.sharepoint.com",
  "https://onedrive.live.com",
];

/** Directives allowed in a <meta> policy (no frame-ancestors, which browsers ignore there). */
function cspDirectives(apiOrigin, dev) {
  const connect = ["'self'", apiOrigin, OFFICE_JS_HOST];
  if (dev) connect.push("wss://localhost:3000"); // webpack-dev-server live reload
  return [
    "default-src 'self'",
    `script-src 'self' ${OFFICE_JS_HOST}`,
    "style-src 'self'",
    "img-src 'self' data:",
    `connect-src ${connect.join(" ")}`,
    "frame-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ];
}

/** Policy for the <meta http-equiv> tag. */
function buildMetaCsp(apiOrigin, dev) {
  return cspDirectives(apiOrigin, dev).join("; ");
}

/** Full policy for the HTTP header: the meta policy plus frame-ancestors for Office only. */
function buildHeaderCsp(apiOrigin, dev) {
  return [...cspDirectives(apiOrigin, dev), `frame-ancestors ${OFFICE_FRAME_ANCESTORS.join(" ")}`].join(
    "; ",
  );
}

/** Headers for the dev server. Production must send the same ones plus HSTS (README). */
function buildHostHeaders(apiOrigin, dev) {
  return {
    "Content-Security-Policy": buildHeaderCsp(apiOrigin, dev),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
  };
}

module.exports = {
  OFFICE_JS_HOST,
  OFFICE_FRAME_ANCESTORS,
  buildMetaCsp,
  buildHeaderCsp,
  buildHostHeaders,
};
