import { useEffect } from "react";
import { AuthProvider, useAuth } from "./auth.jsx";
import { AuthPage } from "./components/AuthForms.jsx";
import ChatPage from "./components/ChatPage.jsx";
import { isUuid, navigate, useRoute } from "./router.js";

function Shell() {
  const { status } = useAuth();
  const route = useRoute();

  useEffect(() => {
    if (status === "authenticated" && route.name !== "chat") navigate("/chat");
  }, [status, route.name]);

  if (status === "loading") {
    return (
      <p className="splash" role="status">
        Loading…
      </p>
    );
  }
  if (status === "anonymous") {
    return <AuthPage mode={route.name === "register" ? "register" : "login"} />;
  }
  const conversationId = route.name === "chat" && isUuid(route.param) ? route.param : null;
  return <ChatPage conversationId={conversationId} />;
}

export default function App() {
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  );
}