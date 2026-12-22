import {
  Outlet,
  createRootRoute,
  createRoute,
  createRouter,
} from "@tanstack/react-router";
import { AppShell } from "./components/AppShell";
import { EditorPage } from "./components/EditorPage";
import { ProjectsPage } from "./components/ProjectsPage";

const rootRoute = createRootRoute({
  component: () => (
    <AppShell>
      <Outlet />
    </AppShell>
  ),
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: ProjectsPage,
});

const editorRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/projects/$jobId",
  validateSearch: (search: Record<string, unknown>) => ({
    tab: (search.tab as string) || "style",
    export: search.export === true || search.export === "1" || search.export === 1,
  }),
  component: EditorPage,
});

const routeTree = rootRoute.addChildren([indexRoute, editorRoute]);

export const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
