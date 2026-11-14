/** API calls go to /api/* on the same origin and are proxied to FastAPI (no CORS, downloads work). */
const API = process.env.API_URL || "http://127.0.0.1:8010";
export default {
  reactStrictMode: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};
