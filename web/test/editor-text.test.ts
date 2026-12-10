import { docToText, textToHtml } from "@/components/manuscript/editor";

describe("textToHtml", () => {
  test("blank-line separated blocks become paragraphs; single newlines become line breaks", () => {
    expect(textToHtml("First line\nsecond line\n\nNext para")).toBe(
      "<p>First line<br>second line</p><p>Next para</p>",
    );
  });

  test("markdown headings map one level down (# to h2, ## to h3, ### to h4)", () => {
    expect(textToHtml("# Part One\n\n## Scene\n\n### Beat")).toBe("<h2>Part One</h2><h3>Scene</h3><h4>Beat</h4>");
  });

  test("quotes become blockquotes and dash or star lines become list items", () => {
    expect(textToHtml("> He said no.")).toBe("<blockquote><p>He said no.</p></blockquote>");
    expect(textToHtml("- milk\n- eggs")).toBe("<ul><li><p>milk</p></li><li><p>eggs</p></li></ul>");
  });

  test("scene breaks become rules", () => {
    expect(textToHtml("End.\n\n* * *\n\nLater.")).toBe("<p>End.</p><hr><p>Later.</p>");
    expect(textToHtml("---")).toBe("<hr>");
  });

  test("text is HTML-escaped so prose cannot inject markup", () => {
    expect(textToHtml('<script>alert("x")</script> & more')).toBe(
      "<p>&lt;script&gt;alert(\"x\")&lt;/script&gt; &amp; more</p>",
    );
  });

  test("empty and whitespace-only input yields no markup", () => {
    expect(textToHtml("")).toBe("");
    expect(textToHtml("\n\n   \n\n")).toBe("");
  });
});

describe("docToText", () => {
  test("paragraphs are separated by a blank line", () => {
    const doc = {
      type: "doc",
      content: [
        { type: "paragraph", content: [{ type: "text", text: "One." }] },
        { type: "paragraph", content: [{ type: "text", text: "Two." }] },
      ],
    };
    expect(docToText(doc)).toBe("One.\n\nTwo.");
  });

  test("headings use one fewer hash than their level, so h2 is '#'", () => {
    const doc = {
      type: "doc",
      content: [
        { type: "heading", attrs: { level: 2 }, content: [{ type: "text", text: "Part" }] },
        { type: "heading", attrs: { level: 3 }, content: [{ type: "text", text: "Scene" }] },
      ],
    };
    expect(docToText(doc)).toBe("# Part\n\n## Scene");
  });

  test("bold and italic marks are written as Markdown", () => {
    const doc = {
      type: "doc",
      content: [{
        type: "paragraph",
        content: [
          { type: "text", text: "plain " },
          { type: "text", text: "loud", marks: [{ type: "bold" }] },
          { type: "text", text: " and " },
          { type: "text", text: "soft", marks: [{ type: "italic" }] },
        ],
      }],
    };
    expect(docToText(doc)).toBe("plain **loud** and *soft*");
  });

  test("hard breaks stay as newlines inside a paragraph", () => {
    const doc = {
      type: "doc",
      content: [{
        type: "paragraph",
        content: [{ type: "text", text: "a" }, { type: "hardBreak" }, { type: "text", text: "b" }],
      }],
    };
    expect(docToText(doc)).toBe("a\nb");
  });

  test("blockquotes prefix every line with '> '", () => {
    const doc = {
      type: "doc",
      content: [{
        type: "blockquote",
        content: [{ type: "paragraph", content: [{ type: "text", text: "quoted" }] }],
      }],
    };
    expect(docToText(doc)).toBe("> quoted");
  });

  test("bullet lists use '-' and ordered lists are numbered", () => {
    const item = (t: string) => ({ type: "listItem", content: [{ type: "paragraph", content: [{ type: "text", text: t }] }] });
    expect(docToText({ type: "doc", content: [{ type: "bulletList", content: [item("milk"), item("eggs")] }] }))
      .toBe("- milk\n- eggs");
    expect(docToText({ type: "doc", content: [{ type: "orderedList", content: [item("first"), item("second")] }] }))
      .toBe("1. first\n2. second");
  });

  test("horizontal rules become the scene-break marker and empty blocks are dropped", () => {
    const doc = {
      type: "doc",
      content: [
        { type: "paragraph", content: [{ type: "text", text: "End." }] },
        { type: "horizontalRule" },
        { type: "paragraph" },
        { type: "paragraph", content: [{ type: "text", text: "Later." }] },
      ],
    };
    expect(docToText(doc)).toBe("End.\n\n* * *\n\nLater.");
  });

  test("an empty document is an empty string", () => {
    expect(docToText({ type: "doc", content: [] })).toBe("");
    expect(docToText({ type: "doc" })).toBe("");
  });
});
