import { render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, test } from "vitest";

function SaveButton() {
  const [status, setStatus] = useState("idle");
  return <button data-status={status} data-testid="save-button" onClick={() => setStatus("saved")}>Save</button>;
}

test("saves", () => {
  render(<SaveButton />);
  const button = screen.getByTestId("save-button");
  button.click();
  expect(button.dataset.status).toBe("saved");
});
