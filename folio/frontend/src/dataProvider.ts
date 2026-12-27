import { reviewProvider } from "./folio/provider";

const localFetch: typeof fetch = (input, init) => {
  const url = new URL(
    input instanceof Request ? input.url : String(input),
    location.origin,
  );
  if (url.origin !== location.origin) throw Error("External requests disabled");
  const headers = new Headers(init?.headers);
  headers.set("X-Folio-Client", "review");
  headers.set("X-Folio-Key", sessionStorage.getItem("folio-key") || "");
  return fetch(input, {
    ...init,
    headers,
    redirect: "error",
    cache: "no-store",
  });
};

export async function bootstrap() {
  const grant = new URLSearchParams(location.hash.slice(1)).get("access");
  if (grant) {
    sessionStorage.setItem("folio-key", grant);
    history.replaceState(null, "", location.pathname);
  }
  return reviewProvider(localFetch);
}
