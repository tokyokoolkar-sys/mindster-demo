import { Shell } from "@/components/Shell";

// One client shell drives sign-in, library and workspace as states rather than routes, so the camera
// move can keep the old screen on stage while the new one arrives.
export default function Page() {
  return <Shell />;
}
