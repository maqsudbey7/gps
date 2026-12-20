import uz from "./uz.json";

const dict: Record<string, string> = uz;

/** Hozircha faqat o'zbekcha; ru/en uchun shu yerda til tanlash qo'shiladi. */
export function t(key: string): string {
  return dict[key] ?? key;
}
