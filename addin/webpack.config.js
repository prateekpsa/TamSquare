/* eslint-disable no-undef */
// Minimal equivalent of the Office Yeoman shared-runtime template (Excel, TypeScript, React).
//
// Build-time settings (environment variables):
//   TAMSQUARE_API_BASE   API origin, default http://127.0.0.1:8000 (calls go to {API_BASE}/api/v1)
//   TAMSQUARE_WEB_APP    Web app origin for "open in web app" links, default http://localhost:5173
//   ADDIN_PUBLIC_URL     Where the built add-in is hosted; rewrites https://localhost:3000/ in the
//                        copied manifest for production builds.

const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const webpack = require("webpack");
const devCerts = require("office-addin-dev-certs");
const CopyWebpackPlugin = require("copy-webpack-plugin");
const CustomFunctionsMetadataPlugin = require("custom-functions-metadata-plugin");
const HtmlWebpackPlugin = require("html-webpack-plugin");
const { buildMetaCsp, buildHostHeaders } = require("./csp");

const urlDev = "https://localhost:3000/";
const urlProd = process.env.ADDIN_PUBLIC_URL || urlDev;
const apiBase = (process.env.TAMSQUARE_API_BASE || "http://127.0.0.1:8000").replace(/\/+$/, "");
const apiOrigin = new URL(apiBase).origin;
const webAppBase = (process.env.TAMSQUARE_WEB_APP || "http://localhost:5173").replace(/\/+$/, "");

// taskpane.css is copied, not bundled (no style-loader: the CSP allows no runtime-injected styles).
// Office caches add-in files hard, so the page links it with a content hash in the query string;
// taskpane.html itself must be served with Cache-Control: no-cache (README).
function stylesheetHref() {
  const css = fs.readFileSync(path.resolve(__dirname, "src/taskpane/taskpane.css"));
  return `taskpane.css?v=${crypto.createHash("sha256").update(css).digest("hex").slice(0, 10)}`;
}

async function getHttpsOptions() {
  const httpsOptions = await devCerts.getHttpsServerOptions();
  return { ca: httpsOptions.ca, key: httpsOptions.key, cert: httpsOptions.cert };
}

module.exports = async (env, options) => {
  const dev = options.mode === "development";
  return {
    devtool: "source-map",
    entry: {
      taskpane: "./src/taskpane/index.tsx",
    },
    output: {
      path: path.resolve(__dirname, "dist"),
      filename: "[name].js",
      clean: true,
    },
    resolve: {
      extensions: [".ts", ".tsx", ".js"],
    },
    module: {
      rules: [
        {
          test: /\.tsx?$/,
          exclude: /node_modules/,
          use: { loader: "ts-loader", options: { configFile: "tsconfig.build.json" } },
        },
      ],
    },
    performance: { hints: false },
    plugins: [
      new CustomFunctionsMetadataPlugin({
        output: "functions.json",
        input: "./src/functions/functions.ts",
      }),
      new HtmlWebpackPlugin({
        filename: "taskpane.html",
        template: "./src/taskpane/taskpane.html",
        chunks: ["taskpane"],
        templateParameters: { csp: buildMetaCsp(apiOrigin, dev), cssHref: stylesheetHref() },
      }),
      new CopyWebpackPlugin({
        patterns: [
          { from: "assets/*", to: "assets/[name][ext]" },
          { from: "assets/fonts/*", to: "assets/fonts/[name][ext]" },
          { from: "assets/help.html", to: "help.html" },
          { from: "src/taskpane/taskpane.css", to: "taskpane.css" },
          {
            from: "manifest*.xml",
            to: "[name][ext]",
            transform(content) {
              return dev ? content : content.toString().replace(new RegExp(urlDev, "g"), urlProd);
            },
          },
        ],
      }),
      new webpack.DefinePlugin({
        __API_BASE__: JSON.stringify(apiBase),
        __WEB_APP_BASE__: JSON.stringify(webAppBase),
      }),
    ],
    devServer: {
      // Same security headers as production (csp.js). functions.json is fetched cross-origin by
      // Excel on the web, hence the open CORS header on this public, static content.
      headers: { ...buildHostHeaders(apiOrigin, true), "Access-Control-Allow-Origin": "*" },
      server: {
        type: "https",
        options: env.WEBPACK_BUILD || options.https !== undefined ? options.https : await getHttpsOptions(),
      },
      port: process.env.npm_package_config_dev_server_port || 3000,
      hot: false,
    },
  };
};
