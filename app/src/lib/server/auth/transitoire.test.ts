import { afterEach, describe, expect, it, vi } from 'vitest';
import { fakeCookies } from './cookies.testutil';
import { sign } from './session';
import {
	MAX_FLOWS,
	destroyIdToken,
	readIdToken,
	saveFlow,
	saveIdToken,
	takeFlow
} from './transitoire';

const SECRET = 'a'.repeat(40);
const flow = (state: string) => ({ state, nonce: 'n', verifier: 'v', retour: '/x' });
const S1 = 'state-un-0123456789';
const S2 = 'state-deux-0123456789';

afterEach(() => vi.useRealTimers());

describe('état du flux OIDC', () => {
	it("ne sert qu'une fois", () => {
		const { cookies } = fakeCookies();
		saveFlow(cookies, flow(S1), SECRET, false);
		expect(takeFlow(cookies, S1, SECRET, false)).toEqual(flow(S1));
		expect(takeFlow(cookies, S1, SECRET, false)).toBeNull();
	});

	it('accepte deux connexions en parallèle', () => {
		const { cookies } = fakeCookies();
		saveFlow(cookies, flow(S1), SECRET, false);
		saveFlow(cookies, flow(S2), SECRET, false);
		expect(takeFlow(cookies, S2, SECRET, false)).toEqual(flow(S2));
		expect(takeFlow(cookies, S1, SECRET, false)).toEqual(flow(S1));
	});

	it('borne le nombre de flux en cours en abandonnant le plus ancien', () => {
		vi.useFakeTimers();
		const { cookies, jar } = fakeCookies();
		const states = Array.from({ length: MAX_FLOWS + 2 }, (_, i) => `state-${i}-0123456789abc`);
		for (const s of states) {
			saveFlow(cookies, flow(s), SECRET, false);
			vi.advanceTimersByTime(1000);
		}
		expect(jar.size).toBe(MAX_FLOWS);
		expect(takeFlow(cookies, states[0], SECRET, false)).toBeNull();
		expect(takeFlow(cookies, states.at(-1)!, SECRET, false)).not.toBeNull();
	});

	it('expire au bout de dix minutes', () => {
		vi.useFakeTimers();
		const { cookies } = fakeCookies();
		saveFlow(cookies, flow(S1), SECRET, false);
		vi.advanceTimersByTime(11 * 60 * 1000);
		expect(takeFlow(cookies, S1, SECRET, false)).toBeNull();
	});

	it('refuse un état falsifié, un state absent ou mal formé, un cookie recopié sous un autre state', () => {
		const { cookies, jar } = fakeCookies();
		saveFlow(cookies, flow(S1), SECRET, false);
		expect(takeFlow(cookies, null, SECRET, false)).toBeNull();
		expect(takeFlow(cookies, '../x', SECRET, false)).toBeNull();
		jar.set(`kv_oidc_${S2}`, jar.get(`kv_oidc_${S1}`)!);
		expect(takeFlow(cookies, S2, SECRET, false)).toBeNull();
		// Avant-dernier caractère de la signature, toujours changé : le dernier caractère base64url de
		// 32 octets ne porte que 4 bits utiles (« A » et « B » s'y décodent pareil), d'où un test instable.
		const signe = jar.get(`kv_oidc_${S1}`)!;
		const i = signe.length - 2;
		jar.set(
			`kv_oidc_${S1}`,
			signe.slice(0, i) + (signe[i] === 'A' ? 'B' : 'A') + signe.slice(i + 1)
		);
		expect(takeFlow(cookies, S1, SECRET, false)).toBeNull();
	});

	it('refuse un cookie signé avec un autre secret', () => {
		const { cookies, jar } = fakeCookies();
		jar.set(`kv_oidc_${S1}`, sign({ ...flow(S1), exp: 9_999_999_999 }, 'b'.repeat(40)));
		expect(takeFlow(cookies, S1, SECRET, false)).toBeNull();
	});
});

describe("jeton d'identité (id_token_hint)", () => {
	it('se relit, expire en une heure, se supprime', () => {
		vi.useFakeTimers();
		const { cookies, options } = fakeCookies();
		saveIdToken(cookies, 'jeton', SECRET, true);
		expect(options.get('__Host-kv_idt')).toMatchObject({
			httpOnly: true,
			secure: true,
			maxAge: 3600
		});
		expect(readIdToken(cookies, SECRET, true)).toBe('jeton');
		expect(readIdToken(cookies, 'b'.repeat(40), true)).toBeNull();
		vi.advanceTimersByTime(3601 * 1000);
		expect(readIdToken(cookies, SECRET, true)).toBeNull();
		saveIdToken(cookies, 'jeton', SECRET, true);
		destroyIdToken(cookies, true);
		expect(readIdToken(cookies, SECRET, true)).toBeNull();
	});
});
