// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ReplyContent } from "../ReplyContent";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

// Exact relevant Markdown from the saved reply: the model omitted fences and put
// the declaration in a nested bullet. No conversation identifiers or other text.
const savedSketch = `- Example sketch:
  - @Configuration
    public class AppConfig {
        @Bean
        public AdminService adminService(DependencyA depA, DependencyB depB) {
            // custom construction logic
            return new AdminService(depA, depB, someConfig);
        }

        @Bean
        public DependencyA dependencyA() { return new DependencyA(...); }

        @Bean
        public DependencyB dependencyB() { return new DependencyB(...); }
    }`;

const expectedCode = `@Configuration
public class AppConfig {
    @Bean
    public AdminService adminService(DependencyA depA, DependencyB depB) {
        // custom construction logic
        return new AdminService(depA, depB, someConfig);
    }

    @Bean
    public DependencyA dependencyA() { return new DependencyA(...); }

    @Bean
    public DependencyB dependencyB() { return new DependencyB(...); }
}`;

it("recovers the saved unfenced Java sketch with its indentation and copyable code", async () => {
  const user = userEvent.setup();
  const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
  const { container } = render(<ReplyContent text={savedSketch} />);
  const code = screen.getByRole("region", { name: "java code" });
  expect(code.textContent).toBe(expectedCode);
  expect(code.querySelector("code code")).toBeNull();
  expect(container.textContent).toContain("Example sketch:");
  await user.click(screen.getByRole("button", { name: "Copy java code" }));
  expect(write).toHaveBeenCalledWith(expectedCode);
});

it("keeps annotation explanations and incomplete declarations as ordinary Markdown", () => {
  const { container } = render(<ReplyContent text={"- @Configuration defines a configuration class.\n- Use @Bean with `public class AppConfig {}`.\n- @Configuration\n  public class Incomplete {\n      @Bean"} />);
  expect(container.querySelector("pre")).toBeNull();
  expect(screen.getByText("public class AppConfig {}", { selector: "code" })).toBeTruthy();
});

it("keeps recovered code literal without decoding entities or mounting HTML", () => {
  const { container } = render(<ReplyContent text={'- @Configuration\n  public class Example {\n      String value = "<script>alert(1)</script>&amp;";\n  }'} />);
  expect(screen.getByRole("region", { name: "java code" }).textContent).toBe('@Configuration\npublic class Example {\n    String value = "<script>alert(1)</script>&amp;";\n}');
  expect(container.querySelector("script")).toBeNull();
});
