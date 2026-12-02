import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { LanguageProvider } from "./i18n";
import { AuthProvider } from "./context/AuthContext";
import { AppearanceProvider, applyToDocument, readStored } from "./context/AppearanceContext";
import "./index.css";

applyToDocument(readStored()); // before first paint: no flash of the wrong theme

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 30_000 } },
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <AppearanceProvider>
          <LanguageProvider>
            <App />
          </LanguageProvider>
          </AppearanceProvider>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
