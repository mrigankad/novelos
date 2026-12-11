// Liveness probe for the web container (Docker HEALTHCHECK, load balancers).
// Answers from this process alone, so a studio whose API is down still reports that the web tier is up.
// force-static: the desktop export (output: "export") rejects force-dynamic. The response is the
// same constant either way, so the container probe behaves the same.
export const dynamic = "force-static";

export function GET() {
  return Response.json({ status: "ok" });
}
