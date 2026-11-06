// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { ReplyContent } from '../ReplyContent';
afterEach(cleanup);
it('recognizes plain section titles, bullet labels and annotation references', () => {
  render(<ReplyContent text={'Disambiguation options\n\n- The problem: Use @Autowired with NoUniqueBeanDefinitionException.\n- @Qualifier("paymentStripe"): Select a bean.'} />);
  expect(screen.getByRole('heading', { name: 'Disambiguation options' })).toBeTruthy();
  expect(screen.getByText('The problem:', { selector: 'strong' })).toBeTruthy();
  expect(screen.getByText('@Autowired', { selector: 'code' })).toBeTruthy();
  expect(screen.getByText('NoUniqueBeanDefinitionException', { selector: 'code' })).toBeTruthy();
});
it('preserves prose, emails, explicit code and literal HTML', () => {
  const { container } = render(<ReplyContent text={'This is an ordinary sentence.\n\n- Contact: person@Example.com\n\n```java\n@Autowired private Service service;\n```\n\n<script>alert(1)</script>'} />);
  expect(container.querySelector('h3')).toBeNull();
  expect(screen.getByText(/person@Example.com/).querySelector('code')).toBeNull();
  expect(container.querySelector('pre code')?.textContent).toBe('@Autowired private Service service;');
  expect(container.querySelector('script')).toBeNull();
});
it('does not promote the unfinished streaming tail or a long paragraph', () => {
  const { container } = render(<ReplyContent streaming text={'A heading candidate'} />);
  expect(container.querySelector('h3')).toBeNull();
});
