import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import { ApiError } from "./api/client";
import { App } from "./App";
import { AuthProvider } from "./auth/AuthProvider";
import "./index.css";
import "./layout/theme";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Trying again helps when the server is down, not when it said no.
      retry: (count, error) => {
        const refused = error instanceof ApiError && error.status >= 400 && error.status < 500;
        return count < 2 && !refused;
      },
    },
  },
});

const root = document.getElementById("root");
if (!root) throw new Error("Missing #root element");

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
