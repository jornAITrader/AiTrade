/**
 * Gold AI Trader - Cloudflare Worker deployment shell.
 * Serves the existing dashboard from ./public.
 *
 * IMPORTANT: The original market-data API uses the Windows-only MetaTrader5
 * Python package. Cloudflare Workers cannot run that terminal/package. Until
 * a supported broker market-data API is selected and implemented, API routes
 * intentionally return 503 rather than fabricate prices or signals.
 */
export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/api/health") {
      return Response.json({
        status: "deployed",
        frontend: "online",
        market_data: "not_configured",
        message: "Dashboard is deployed. A Cloudflare-compatible broker data API has not been connected yet."
      }, {
        headers: { "Cache-Control": "no-store" }
      });
    }

    if (url.pathname.startsWith("/api/")) {
      return Response.json({
        detail: "Trading backend is not connected. The original backend requires the MetaTrader 5 desktop terminal and the Windows-only MetaTrader5 Python package. Configure a supported broker API before enabling live prices or signals. No market data or trading signal is being simulated."
      }, {
        status: 503,
        headers: { "Cache-Control": "no-store" }
      });
    }

    return env.ASSETS.fetch(request);
  }
};
