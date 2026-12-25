import { Empty } from "./common";

export function NotBuilt({ name }: { name: string }) {
  return <Empty title={`${name}: not built yet`} />;
}
