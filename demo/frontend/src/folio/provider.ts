import type { DataProvider } from "react-admin";
import {
  createDataProviderSync,
  loadAdminYamlFromUrl,
  normalizeAdminYaml,
} from "safrs-jsonapi-client";

export async function reviewProvider(transport: typeof fetch) {
  const raw = await loadAdminYamlFromUrl("/ui/admin/admin.yaml", transport);
  const schema = normalizeAdminYaml(raw);
  if (
    !schema.resources.Item ||
    !schema.resources.Detail ||
    !schema.resources.Transaction ||
    !schema.resources.Document ||
    !schema.resources.Finding ||
    !schema.resources.Supplier
  )
    throw Error("Missing review schema");
  const provider = createDataProviderSync({
    schema,
    autoIncludeToOne: false,
    apiRoot: new URL("/api/", location.origin).href,
    fetch: transport,
  });
  return { schema, dataProvider: provider as unknown as DataProvider };
}
