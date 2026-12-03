//! A bank account with refined types, a ghost ledger and an action invariant.
//!
//! Expected:
//!     small_account_model: PASS

use temporal_typing::{Model, Spec, prime, spec, such_that};

#[such_that(|x| x > 0)]
pub type Positive = i64;

#[such_that(|x| x >= 0)]
pub type NonNegative = i64;

#[derive(Spec)]
pub struct BankAccount {
    #[constant]
    owner: &'static str,
    #[constant]
    credit_limit: NonNegative,
    #[state]
    balance: i64,
    #[ghost]
    ledger: Vec<i64>,
}

#[spec(
    valid_owner = assume(|s| !s.owner.is_empty()),
    init = init(|s| s.balance == 0 && s.ledger.is_empty()),
    within_limit = invariant(|s| s.balance >= -s.credit_limit),
    ledger_matches_balance = invariant(|s| s.ledger.iter().sum::<i64>() == s.balance),
    ledger_append_only = action_invariant(|s| prime(s.ledger).starts_with(&s.ledger)),
)]
impl BankAccount {
    pub fn new(owner: &'static str, credit_limit: NonNegative) -> Self {
        Self {
            owner,
            credit_limit,
            balance: 0,
            ledger: Vec::new(),
        }
    }

    #[pure]
    pub fn available(&self) -> NonNegative {
        self.balance + self.credit_limit
    }

    #[action(|s, amount| prime(s.balance) == s.balance + amount && prime(s.ledger) == [s.ledger.as_slice(), &[amount]].concat())]
    #[modifies(balance, ledger)]
    pub fn deposit(&mut self, amount: Positive) {
        self.balance += amount;
    }

    #[requires(|s, amount| amount <= s.available())]
    #[action(|s, amount| prime(s.balance) == s.balance - amount && prime(s.ledger) == [s.ledger.as_slice(), &[-amount]].concat())]
    #[ensures(|_s, result, amount| result == amount)]
    #[modifies(balance, ledger)]
    pub fn withdraw(&mut self, amount: Positive) -> Positive {
        self.balance -= amount;
        amount
    }
}

pub fn small_account_model() -> Model<BankAccount> {
    Model::<BankAccount>::new()
        .constant("owner", "alice")
        .constant("credit_limit", 2)
        .domain::<Positive>([1, 2, 3])
        .state_constraint(|s| s.ledger.len() <= 4)
}

fn main() {
    let mut account = BankAccount::new("alice", 2);
    account.deposit(3);
    assert_eq!(account.withdraw(4), 4);
    assert_eq!(account.available(), 1);
}
