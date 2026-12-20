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
  expect(t("yo'q.kalit")).toBe("yo'q.kalit");
  localStorage.setItem("lang", "xx");
  expect(getLang()).toBe("uz");
});

import ru from "./ru.json";
import en from "./en.json";
import uz from "./uz.json";

test("ru va en barcha o'zbekcha kalitlarni qamraydi, {parametr}lar mos", () => {
  const ph = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort().join();
  for (const [name, d] of [["ru", ru], ["en", en]] as const) {
    const missing = Object.keys(uz).filter((k) => !(k in d));
    expect(missing, `${name} da yo'q kalitlar`).toEqual([]);
    const bad = Object.keys(uz).filter((k) => ph((uz as Record<string, string>)[k]) !== ph((d as Record<string, string>)[k]));
    expect(bad, `${name} da {parametr} mos emas`).toEqual([]);
  }
});
