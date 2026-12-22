import { Button } from "@app/design-system";

function CheckoutButton({ onClick }: { onClick: () => void }) {
  return <button className="primary" onClick={onClick}>Pay now</button>;
}

export function Checkout({ submit }: { submit: () => void }) {
  return <CheckoutButton onClick={submit} />;
}

void Button;
