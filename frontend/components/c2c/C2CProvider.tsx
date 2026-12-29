'use client';
import { createContext, useContext } from 'react';
import { C2C_CLOSED, type C2CFlags } from '@/lib/c2c-flags';

const C2CContext = createContext<C2CFlags>(C2C_CLOSED);

/** Flags of C2C for client components; the value comes from the root layout (server). */
export function C2CProvider({ flags, children }: { flags: C2CFlags; children: React.ReactNode }) {
  return <C2CContext.Provider value={flags}>{children}</C2CContext.Provider>;
}

export function useC2C(): C2CFlags {
  return useContext(C2CContext);
}
