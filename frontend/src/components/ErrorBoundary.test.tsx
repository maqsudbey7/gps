import { render, screen } from "@testing-library/react";
import ErrorBoundary from "./ErrorBoundary";

function Boom({ explode }: { explode: boolean }) {
  if (explode) throw new Error("kutilmagan");
  return <p>soz</p>;
}

test("xato butun ilovani bo'shatmaydi: xabar ko'rsatadi, boshqa sahifaga o'tilganda tiklanadi", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  const { rerender } = render(<ErrorBoundary resetKey="/a"><Boom explode /></ErrorBoundary>);
  expect(screen.getByRole("alert")).toHaveTextContent("kutilmagan xatolik");
  expect(screen.getByRole("button", { name: "Sahifani yangilash" })).toBeInTheDocument();
  rerender(<ErrorBoundary resetKey="/b"><Boom explode={false} /></ErrorBoundary>);
  expect(screen.getByText("soz")).toBeInTheDocument();
});
