import { afterEach, expect, test } from "vitest";
import { getLang, t } from "./index";

afterEach(() => localStorage.clear());

test("til tanlovi: standart uz, ru va en tarjima beradi, tarjimasi yo'q kalit o'zbekchaga qaytadi", () => {
  expect(getLang()).toBe("uz");
  expect(t("nav.fuel")).toBe("Yoqilg'i");
  localStorage.setItem("lang", "ru");
  expect(t("nav.fuel")).toBe("Топливо");
  localStorage.setItem("lang", "en");
  expect(t("nav.fuel")).toBe("Fuel");
  expect(t("nt.phone.save")).toBe("Saqlash");        // en da yo'q -> uz
  expect(t("yo'q.kalit")).toBe("yo'q.kalit");
  localStorage.setItem("lang", "xx");
  expect(getLang()).toBe("uz");
});
