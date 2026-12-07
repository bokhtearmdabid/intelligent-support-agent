import { useEffect } from "react";
import { AuthPage } from "./components/AuthForms.jsx";
import ChatPage from "./components/ChatPage.jsx";
import StaffPage from "./components/StaffPage.jsx";
import { isStaff } from "./roles.js";
import { isUuid, navigate, useRoute } from "./router.js";
import { AuthProvider } from "./auth.jsx";
import { useAuth } from "./useAuth.js";

function Shell() {
  const { status, user } = useAuth();
  const route = useRoute();
  const staff = isStaff(user);

  useEffect(() => {
    if (status !== "authenticated") return;
    const allowed = route.name === "chat" || (route.name === "staff" && staff);
    if (!allowed) navigate("/chat");
  }, [status, route.name, staff]);

  if (status === "loading") {
    return <p className="splash" role="status">Loading…</p>;
  }

  if (status === "anonymous") {
    return <AuthPage mode={route.name === "register" ? "register" : "login"} />;
  }

  if (route.name === "staff" && staff) {
    return <StaffPage requestId={isUuid(route.param) ? route.param : null} />;
  }

  const conversationId =
    route.name === "chat" && isUuid(route.param) ? route.param : null;

  return <ChatPage conversationId={conversationId} />;
}

export default function App() {
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  );
}
