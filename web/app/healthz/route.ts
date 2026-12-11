// Liveness probe for the web container (Docker HEALTHCHECK, load balancers).
// Answers from this process alone, so a studio whose API is down still reports that the web tier is up.
export const dynamic = "force-dynamic";

export function GET() {
  return Response.json({ status: "ok" });
}
