import React from "react";
import ReactDOM from "react-dom/client";
import { RouterProvider } from "@tanstack/react-router";
import { router } from "./router";
import "./styles/app.css";
import { Tooltip } from "@base-ui/react/tooltip";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Tooltip.Provider delay={350}>
      <RouterProvider router={router} />
    </Tooltip.Provider>
  </React.StrictMode>,
);
