// A price at the precision it carries: up to 6 decimals, trailing zeros
// dropped, never fewer than 2. Rounding every price to 2 decimals showed an
// M6E entry of 1.0946, its last of 1.0910 and its stop of 1.0946 all as
// "1.09"; currencies and rates move in the 3rd to 5th decimal (ZN ticks are
// 1/64 of a point: 107.40625).
export function formatPrice(value: number): string {
  if (!Number.isFinite(value)) return '';
  const [whole, frac = ''] = value.toFixed(6).split('.');
  return `${whole}.${frac.replace(/0+$/, '').padEnd(2, '0')}`;
}
