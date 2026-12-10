import { activeMention, completeMention } from "@/components/agents/mention";

describe("activeMention", () => {
  test("returns the partial name after a leading @", () => {
    expect(activeMention("@Ir", 3)).toBe("Ir");
    expect(activeMention("@", 1)).toBe("");
  });

  test("opens after whitespace, mid-sentence", () => {
    expect(activeMention("ask @Iris about", 9)).toBe("Iris");
    expect(activeMention("line one\n@Ro", 12)).toBe("Ro");
  });

  test("uses the caret, not the end of the text", () => {
    expect(activeMention("@Iris tell me", 2)).toBe("I");
    expect(activeMention("hi @Iris", 3)).toBeNull();
  });

  test("does not open inside an email address or after a second @", () => {
    expect(activeMention("mail name@example.com", 22)).toBeNull();
    expect(activeMention("@Iris @", 7)).toBe("");
    expect(activeMention("@Iris@", 6)).toBeNull();
  });

  test("closes once a space follows the name", () => {
    expect(activeMention("@Iris ", 6)).toBeNull();
    expect(activeMention("plain text", 5)).toBeNull();
  });
});

describe("completeMention", () => {
  test("replaces the partial mention before the caret with the full name and a space", () => {
    const r = completeMention("ask @Ir", 7, "Iris");
    expect(r).toEqual({ text: "ask @Iris ", caret: 10 });
  });

  test("keeps the text after the caret and places the caret after the inserted name", () => {
    const r = completeMention("@Ir and more", 3, "Iris");
    expect(r.text).toBe("@Iris  and more");
    expect(r.caret).toBe(6);
  });

  test("treats $ in the name literally", () => {
    expect(completeMention("@", 1, "Cost$1").text).toBe("@Cost$1 ");
  });
});
