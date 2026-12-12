import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { NavList, SettingsNav } from "@/components/sidebar";

let path = "/";
vi.mock("next/navigation", () => ({ usePathname: () => path }));

const show = (at: string) => {
  path = at;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { enabled: false } } })}><NavList /><SettingsNav /></QueryClientProvider>);
};
const current = () => screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page").map((a) => a.textContent);

test("a book's pages sit in four groups, with settings apart", () => {
  show("/p/b1");
  expect(screen.getAllByRole("group").map((g) => g.getAttribute("aria-label"))).toEqual(["Write", "Story", "Assistants", "Publish"]);
  expect(within(screen.getByRole("navigation", { name: "Settings" })).getAllByRole("link")).toHaveLength(2);
  expect(current()).toEqual(["Manuscript"]);
});

test("Manuscript stays active while writing a chapter", () => {
  show("/p/b1/write/3");
  expect(current()).toEqual(["Manuscript"]);
});

test("without a book only the library and settings show", () => {
  show("/");
  expect(screen.queryByRole("group")).not.toBeInTheDocument();
  expect(current()).toEqual(["Library"]);
});
