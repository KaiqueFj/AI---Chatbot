"use client";

import { createContext, useContext } from "react";
import type { ApiAccess } from "./api";

export const AdminAccess = createContext<ApiAccess>({});
export const useAdmin = () => useContext(AdminAccess);
